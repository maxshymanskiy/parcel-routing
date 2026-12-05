import json
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.core.config import settings
from parcel_routing.modules.auth.service import AuthService
from parcel_routing.modules.planning.catalog_inputs import calculate_catalog_plan
from parcel_routing.modules.planning.schemas import (
    PlanResult,
)

from ..batches.exceptions import BatchOrderNotFound, BatchRevisionConflict
from ..batches.repository import BatchRepository
from ..batches.service import get_batch
from ..models import ShopOrder
from ..repository import OrderRepository
from ..shipments.repository import has_blocking_registrations
from .exceptions import (
    CoverageAcknowledgementRequired,
    IncompletePlan,
    PlanningConflict,
    PlanVersionNotFound,
)
from .models import OrderDecision, PlanVersion, RouteLock
from .policies import order_input
from .repository import PlanRepository
from .schemas import (
    ConfirmPlanRequest,
    DecisionRequest,
    ReviewedPlanRequest,
    VersionDetail,
    VersionSummary,
)


def plan_token(plan: PlanResult) -> str:
    payload = json.dumps(
        plan.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return sha256(payload.encode()).hexdigest()


class BatchPlanService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = PlanRepository(session)
        self.orders = OrderRepository(session)
        self.auth = AuthService(session)

    async def calculate(
        self,
        shop_id: UUID,
        batch_id: UUID,
        revision: int,
        trial_order_id: UUID | None = None,
    ) -> tuple[PlanResult, list[UUID]]:
        batch = await get_batch(
            self.session, shop_id, batch_id, revision=revision, read_lock=True
        )
        strategy = batch.strategy
        batches = BatchRepository(self.session)
        rows = await batches.list_orders(batch.id)
        packing = await batches.packing_by_order([order["order_id"] for order in rows])
        working = [
            order
            for order in rows
            if any(
                parcel.handed_over_at is None for parcel in packing[order["order_id"]]
            )
        ]
        ids = [order["order_id"] for order in working]
        if trial_order_id is not None and trial_order_id not in ids:
            raise BatchOrderNotFound
        decisions = await self.repository.latest_decisions(ids)
        locks = await self.repository.active_locks(batch.id)
        inputs = [
            order_input(
                order, packing[order_id], decisions.get(order_id), locks.get(order_id)
            )
            for order, order_id in zip(working, ids, strict=True)
        ]
        locked_ids = [order_id for order_id in ids if order_id in locks]
        # Release the consistent input snapshot before tariff and spatial search.
        await self.session.commit()
        plan = await calculate_catalog_plan(
            self.session,
            inputs,
            strategy=strategy,
            handover_costs=settings.shop_handover_kop.get(shop_id),
            trial_order_id=trial_order_id,
        )
        return plan, locked_ids

    async def _reviewed_plan(
        self,
        shop_id: UUID,
        batch_id: UUID,
        request: ReviewedPlanRequest,
        trial_order_id: UUID | None = None,
    ) -> PlanResult:
        plan, _ = await self.calculate(
            shop_id, batch_id, request.revision, trial_order_id
        )
        if plan_token(plan) != request.token:
            raise BatchRevisionConflict
        return plan

    async def _lock_order(
        self, shop_id: UUID, batch_id: UUID, order_id: UUID
    ) -> ShopOrder:
        await self.auth.lock_shop_for_changes(shop_id)
        order = await self.orders.lock_work_order(shop_id, order_id)
        if order is None or order.current_batch_id != batch_id:
            raise BatchOrderNotFound
        return order

    async def record_decision(
        self,
        shop_id: UUID,
        author_id: UUID,
        batch_id: UUID,
        order_id: UUID,
        request: DecisionRequest,
    ) -> int:
        plan = await self._reviewed_plan(shop_id, batch_id, request, order_id)
        option = (
            getattr(plan.trial, request.choice)
            if plan.trial and request.choice
            else None
        )
        if request.point_id is not None and plan.trial is not None:
            option = next(
                (
                    offered
                    for offered in plan.trial.single_point_options
                    if offered.point_id == request.point_id
                ),
                None,
            )
        if request.kind != "declined" and (option is None or not option.assignments):
            raise PlanningConflict
        order = await self._lock_order(shop_id, batch_id, order_id)
        batch = await get_batch(
            self.session, shop_id, batch_id, revision=request.revision, lock=True
        )
        if not order.allow_alternatives or await self.repository.active_lock(order_id):
            raise PlanningConflict
        last = await self.repository.last_decision_number(order_id)
        self.session.add(
            OrderDecision(
                order_id=order_id,
                batch_id=batch.id,
                author_id=author_id,
                kind=request.kind,
                number=last + 1,
                packing_revision=order.packing_revision,
                option=option.model_dump(mode="json", exclude={"point_id"})
                if option
                else None,
            )
        )
        if option is not None:
            batch.revision += 1
        revision = batch.revision
        await self.session.commit()
        return revision

    async def lock_route(
        self,
        shop_id: UUID,
        author_id: UUID,
        batch_id: UUID,
        order_id: UUID,
        request: ReviewedPlanRequest,
    ) -> int:
        plan = await self._reviewed_plan(shop_id, batch_id, request)
        proposed = next(
            (order for order in plan.orders if order.order_id == order_id), None
        )
        if proposed is None or not proposed.assignments:
            raise IncompletePlan
        order = await self._lock_order(shop_id, batch_id, order_id)
        batch = await get_batch(
            self.session, shop_id, batch_id, revision=request.revision, lock=True
        )
        if await self.repository.active_lock(order_id) is not None:
            raise PlanningConflict
        parcel_ids = await self.repository.working_parcel_ids(order.id)
        if parcel_ids != {item.parcel_id for item in proposed.assignments}:
            raise IncompletePlan
        decision = (await self.repository.latest_decisions([order_id])).get(order_id)
        self.session.add(
            RouteLock(
                shop_id=shop_id,
                order_id=order_id,
                batch_id=batch_id,
                author_id=author_id,
                decision_id=decision.id if decision else None,
                packing_revision=order.packing_revision,
                assignments=[
                    item.model_dump(mode="json") for item in proposed.assignments
                ],
            )
        )
        batch.revision += 1
        revision = batch.revision
        await self.session.commit()
        return revision

    async def release_route(
        self, shop_id: UUID, batch_id: UUID, order_id: UUID, revision: int
    ) -> int:
        await self._lock_order(shop_id, batch_id, order_id)
        batch = await get_batch(
            self.session, shop_id, batch_id, revision=revision, lock=True
        )
        lock = await self.repository.active_lock(order_id)
        if lock is None:
            return batch.revision
        if await BatchRepository(self.session).has_handover(
            order_id
        ) or await has_blocking_registrations(self.session, lock.id):
            raise PlanningConflict
        lock.released_at = datetime.now(UTC)
        batch.revision += 1
        new_revision = batch.revision
        await self.session.commit()
        return new_revision

    async def list_versions(
        self, shop_id: UUID, batch_id: UUID
    ) -> list[VersionSummary]:
        await get_batch(self.session, shop_id, batch_id)
        versions = await self.repository.list_versions(batch_id)
        return [
            VersionSummary(
                id=version.id, revision=version.revision, created_at=version.created_at
            )
            for version in versions
        ]

    async def read_version(
        self, shop_id: UUID, batch_id: UUID, version_id: UUID
    ) -> VersionDetail:
        await get_batch(self.session, shop_id, batch_id)
        version = await self.repository.find_version(batch_id, version_id)
        if version is None:
            raise PlanVersionNotFound
        cancelled = await self.repository.cancelled_order_ids(
            shop_id, [UUID(order["order_id"]) for order in version.snapshot["orders"]]
        )
        return VersionDetail(
            id=version.id,
            revision=version.revision,
            created_at=version.created_at,
            plan=version.snapshot,
            cancelled_order_ids=cancelled,
        )

    async def confirm_plan(
        self,
        shop_id: UUID,
        author_id: UUID,
        batch_id: UUID,
        request: ConfirmPlanRequest,
    ) -> VersionDetail:
        await get_batch(self.session, shop_id, batch_id)
        existing = await self.repository.version_for_review(
            batch_id, request.revision, request.token
        )
        if existing is not None:
            return await self.read_version(shop_id, batch_id, existing.id)
        plan = await self._reviewed_plan(shop_id, batch_id, request)
        if not plan.orders or not plan.totals.complete:
            raise IncompletePlan
        if plan.coverage_warnings and not request.acknowledge_coverage:
            raise CoverageAcknowledgementRequired
        await self.auth.lock_shop_for_changes(shop_id)
        await get_batch(
            self.session, shop_id, batch_id, revision=request.revision, lock=True
        )
        version = await self.repository.version_for_review(
            batch_id, request.revision, request.token
        )
        if version is None:
            version = PlanVersion(
                batch_id=batch_id,
                author_id=author_id,
                revision=request.revision,
                digest=request.token,
                snapshot=plan.model_dump(mode="json"),
            )
            self.session.add(version)
            await self.session.flush()
        result = await self.read_version(shop_id, batch_id, version.id)
        await self.session.commit()
        return result
