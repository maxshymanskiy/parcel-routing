"""Reviewing and confirming the route plan of a batch.

The plan itself is computed by :mod:`parcel_routing.modules.planning`. This module feeds
it the batch as it is now (parcels, buyers' decisions, route locks), and records what the
manager does with the result: decisions, route locks and confirmed plan versions. A plan
is identified by its token, a digest of its content, so a change made after the plan was
shown is noticed and refused with ``BatchRevisionConflict``.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.core.config import settings
from parcel_routing.modules.auth.service import AuthService
from parcel_routing.modules.catalog.service import point_details
from parcel_routing.modules.planning.catalog_inputs import (
    calculate_catalog_plan,
    initial_pickup_tariffs,
)
from parcel_routing.modules.planning.schemas import (
    OrderInput,
    PlanResult,
    PlanTotals,
    TrialOption,
)
from parcel_routing.modules.planning.trial import allow_preview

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
    MapPoint,
    ReviewedPlanRequest,
    SkippedOrder,
    Suggestion,
    SuggestionPage,
    TrialChoice,
    VersionDetail,
    VersionSummary,
)


def plan_token(plan: PlanResult) -> str:
    """Digest of the plan content; the same plan always has the same token."""
    payload = json.dumps(
        plan.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return sha256(payload.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class BatchCalculation:
    """A calculated plan with the data the cabinet shows next to it."""

    plan: PlanResult
    locked_order_ids: list[UUID]
    map_points: list[MapPoint]
    initial_tariffs_kop: dict[UUID, int | None]
    initial_totals: PlanTotals | None
    inputs: list[OrderInput]


#: How many orders one request to :meth:`BatchPlanService.suggest` tries.
MAX_SUGGESTED_ORDERS = 50


def _at_initial_point(order: OrderInput) -> OrderInput:
    """The same order as if every parcel went to the point the buyer chose."""
    return order.model_copy(
        update={
            "allowed_point_ids": None,
            "required_point_by_parcel": None,
            "approved_customer_kop": None,
            "approved_days": None,
            "decision_needs_revalidation": False,
            "locked_assignments": (),
        }
    )


def _best_option(
    current: TrialOption, options: list[tuple[TrialChoice, TrialOption | None]]
) -> tuple[TrialChoice, TrialOption] | None:
    """Pick the trial worth a call: the largest saving, or any priced point
    when the buyer's own point cannot take the parcels.

    Only recommended options that move at least one parcel to another point count.
    """
    current_points = {item.parcel_id: item.point_id for item in current.assignments}
    best = None
    for choice, option in options:
        if option is None or not option.assignments:
            continue
        if not current.assignments:
            return choice, option
        if (
            option.recommendation not in ("RECOMMENDED", "MANAGER_DECISION")
            or {item.parcel_id: item.point_id for item in option.assignments}
            == current_points
        ):
            continue
        gain = (current.customer_kop - option.customer_kop) - (
            option.store_delta_kop or 0
        )
        if best is None or gain > best[0]:
            best = (gain, choice, option)
    return (best[1], best[2]) if best else None


def _skip_reason(
    order: OrderInput, declined: set[UUID]
) -> Literal["LOCKED", "NOT_ALLOWED", "DECIDED", "DECLINED"] | None:
    """Why no alternative is offered for the order (None: it is a candidate)."""
    if order.locked_assignments:
        return "LOCKED"
    if not order.allow_alternatives:
        return "NOT_ALLOWED"
    if not order.decision_needs_revalidation and (
        order.allowed_point_ids is not None
        or order.required_point_by_parcel is not None
        or not allow_preview(order)
    ):
        return "DECIDED"
    if order.id in declined:
        return "DECLINED"
    return None


class BatchPlanService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = PlanRepository(session)
        self.batches = BatchRepository(session)
        self.orders = OrderRepository(session)
        self.auth = AuthService(session)

    async def calculate(
        self,
        shop_id: UUID,
        batch_id: UUID,
        revision: int,
        trial_order_id: UUID | None = None,
        *,
        include_display: bool = False,
    ) -> BatchCalculation:
        """Plan every order of the batch that still has parcels to hand over.

        ``revision`` must be the current batch revision. With ``trial_order_id`` the
        plan also carries the alternatives for that one order. The transaction is
        committed before the tariff search, so the batch is not locked during it.
        ``include_display`` adds the map points or the initial-point tariffs and totals.
        """
        batch = await get_batch(
            self.session, shop_id, batch_id, revision=revision, read_lock=True
        )
        strategy = batch.strategy
        rows = await self.batches.list_orders(batch.id)
        packing = await self.batches.packing_by_order(
            [order["order_id"] for order in rows]
        )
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
        handover_costs = settings.shop_handover_kop.get(shop_id)
        plan = await calculate_catalog_plan(
            self.session,
            inputs,
            strategy=strategy,
            handover_costs=handover_costs,
            trial_order_id=trial_order_id,
        )
        map_points = []
        initial_tariffs = {}
        initial_totals = None
        if include_display and plan.trial is not None:
            trial = plan.trial
            initial_point_id = next(
                order.initial_point_id for order in inputs if order.id == trial.order_id
            )
            options = (
                trial.current,
                trial.best_single_point,
                trial.best_split,
                *trial.single_point_options,
            )
            point_ids = {initial_point_id} | {
                assignment.point_id
                for option in options
                if option is not None
                for assignment in option.assignments
            }
            points = await point_details(self.session, point_ids)
            map_points = [
                MapPoint(
                    id=point.id,
                    carrier_code=point.carrier_code,
                    address=point.address,
                    latitude=point.latitude,
                    longitude=point.longitude,
                )
                for point in points.values()
            ]
        elif include_display:
            initial_tariffs = await initial_pickup_tariffs(
                self.session, inputs, handover_costs=handover_costs
            )
            initial_plan = await calculate_catalog_plan(
                self.session,
                [_at_initial_point(order) for order in inputs],
                strategy=strategy,
                handover_costs=handover_costs,
            )
            initial_totals = initial_plan.totals
        return BatchCalculation(
            plan, locked_ids, map_points, initial_tariffs, initial_totals, inputs
        )

    async def suggest(
        self, shop_id: UUID, batch_id: UUID, revision: int
    ) -> SuggestionPage:
        """Try every order that allows alternatives; nothing changes until a buyer agrees.

        At most :data:`MAX_SUGGESTED_ORDERS` candidates are tried. Orders that are
        not tried are listed with the reason. Suggestions that replace an unavailable
        initial point come first, then the largest total saving.
        """
        base = await self.calculate(shop_id, batch_id, revision)
        names = {order.id: order.external_order_id for order in base.inputs}
        skipped = []
        candidates = []
        declined = await self.repository.declined_orders(
            [order.id for order in base.inputs]
        )
        await self.session.commit()
        for order in base.inputs:
            reason = _skip_reason(order, declined)
            if reason is None:
                candidates.append(order.id)
            else:
                skipped.append(
                    SkippedOrder(
                        order_id=order.id,
                        external_order_id=order.external_order_id,
                        reason=reason,
                    )
                )
        items = []
        for order_id in candidates[:MAX_SUGGESTED_ORDERS]:
            result = await self.calculate(shop_id, batch_id, revision, order_id)
            trial = result.plan.trial
            if trial is None:
                continue
            best = _best_option(
                trial.current,
                [
                    ("best_single_point", trial.best_single_point),
                    ("best_split", trial.best_split),
                ],
            )
            if best is None:
                continue
            choice, option = best
            replaces_unavailable = not trial.current.assignments
            items.append(
                Suggestion(
                    order_id=order_id,
                    reason="INITIAL_UNAVAILABLE" if replaces_unavailable else "SAVING",
                    external_order_id=names[order_id],
                    choice=choice,
                    token=plan_token(result.plan),
                    current=trial.current,
                    proposed=option,
                    customer_saving_kop=0
                    if replaces_unavailable
                    else trial.current.customer_kop - option.customer_kop,
                    store_saving_kop=None
                    if option.store_delta_kop is None
                    else -option.store_delta_kop,
                )
            )
        items.sort(
            key=lambda item: (
                item.reason == "SAVING",
                -(item.customer_saving_kop + (item.store_saving_kop or 0)),
            )
        )
        return SuggestionPage(
            revision=revision,
            checked_count=min(len(candidates), MAX_SUGGESTED_ORDERS),
            items=items,
            skipped=skipped,
        )

    async def _reviewed_plan(
        self,
        shop_id: UUID,
        batch_id: UUID,
        request: ReviewedPlanRequest,
        trial_order_id: UUID | None = None,
    ) -> PlanResult:
        """Recalculate the plan and require it to be the one the manager reviewed."""
        result = await self.calculate(
            shop_id, batch_id, request.revision, trial_order_id
        )
        if plan_token(result.plan) != request.token:
            raise BatchRevisionConflict
        return result.plan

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
        """Record the buyer's answer about an order and return the new batch revision.

        An approval or a required point stores the chosen trial option and bumps the
        batch revision; a refusal is stored without it, so the plan stays valid.
        """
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
        """Freeze the order's planned assignments and return the new batch revision.

        The plan must assign every working parcel of the order; the lock keeps
        the assignments until :meth:`release_route`.
        """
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
        """Release the order's route lock; without a lock the revision is unchanged."""
        await self._lock_order(shop_id, batch_id, order_id)
        batch = await get_batch(
            self.session, shop_id, batch_id, revision=revision, lock=True
        )
        lock = await self.repository.active_lock(order_id)
        if lock is None:
            return batch.revision
        if await self.batches.has_handover(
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
        """Store the reviewed plan as a version; confirming it again returns the same one."""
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
