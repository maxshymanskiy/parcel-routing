import json
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.batches.crud import (
    BatchOrderNotFound,
    BatchRevisionConflict,
    get_batch,
    lock_shop_for_batch_change,
    read_batch,
)
from parcel_routing.batches.schemas import BatchOrderItem
from parcel_routing.config import settings
from parcel_routing.models import Parcel, ShopOrder
from parcel_routing.planning.schemas import (
    Assignment,
    OrderInput,
    ParcelInput,
    PlanResult,
    TrialOption,
)
from parcel_routing.planning.service import calculate_plan
from parcel_routing.shipment_registration.repository import has_blocking_registrations

from .exceptions import (
    CoverageAcknowledgementRequired,
    IncompletePlan,
    PlanningConflict,
    PlanVersionNotFound,
)
from .models import OrderDecision, PlanVersion, RouteLock
from .schemas import (
    ConfirmPlanRequest,
    DecisionRequest,
    ReviewedPlanRequest,
    VersionDetail,
    VersionSummary,
)


async def active_route_lock(session: AsyncSession, order_id: UUID) -> RouteLock | None:
    return await session.scalar(
        select(RouteLock).where(
            RouteLock.order_id == order_id, RouteLock.released_at.is_(None)
        )
    )


def _order_input(
    order: BatchOrderItem, decision: OrderDecision | None, lock: RouteLock | None
) -> OrderInput:
    parcels = tuple(
        ParcelInput.model_validate(parcel.model_dump())
        for parcel in order.parcels
        if parcel.handed_over_at is None
    )
    approved_points = None
    assignment_points = None
    approved_price = None
    approved_days = None
    if decision is not None:
        option = TrialOption.model_validate(decision.option)
        points = tuple(dict.fromkeys(item.point_id for item in option.assignments))
        if len(points) > 1:
            assignment_points = {
                item.parcel_id: item.point_id for item in option.assignments
            }
        elif decision.kind == "required":
            approved_points = points
        else:
            approved_points = tuple(dict.fromkeys((order.pickup_point_id, *points)))
        approved_price = option.customer_kop
        approved_days = option.days
    return OrderInput(
        id=order.order_id,
        external_order_id=order.external_order_id,
        initial_point_id=order.pickup_point_id,
        payer=order.delivery_payer,
        allow_alternatives=order.allow_alternatives,
        parcels=parcels,
        allowed_point_ids=approved_points,
        required_point_by_parcel=assignment_points,
        approved_customer_kop=approved_price,
        approved_days=approved_days,
        decision_needs_revalidation=(
            decision is not None and decision.packing_revision != order.packing_revision
        ),
        locked_assignments=tuple(
            Assignment.model_validate(item) for item in lock.assignments
        )
        if lock
        else (),
    )


async def calculate(
    session: AsyncSession,
    shop_id: UUID,
    batch_id: UUID,
    revision: int,
    trial_order_id: UUID | None = None,
) -> tuple[PlanResult, list[UUID]]:
    batch = await read_batch(session, shop_id, batch_id)
    if batch.revision != revision:
        raise BatchRevisionConflict
    working = [
        order
        for order in batch.orders
        if any(parcel.handed_over_at is None for parcel in order.parcels)
    ]
    ids = [order.order_id for order in working]
    if trial_order_id is not None and trial_order_id not in ids:
        raise BatchOrderNotFound
    latest_decisions = await session.scalars(
        select(OrderDecision)
        .where(OrderDecision.order_id.in_(ids), OrderDecision.kind != "declined")
        .distinct(OrderDecision.order_id)
        .order_by(OrderDecision.order_id, OrderDecision.number.desc())
    )
    decisions = {decision.order_id: decision for decision in latest_decisions}
    active_locks = await session.scalars(
        select(RouteLock).where(
            RouteLock.batch_id == batch_id, RouteLock.released_at.is_(None)
        )
    )
    locks = {lock.order_id: lock for lock in active_locks}
    inputs = [
        _order_input(order, decisions.get(order.order_id), locks.get(order.order_id))
        for order in working
    ]
    locked_ids = [order_id for order_id in ids if order_id in locks]
    # Release the consistent input snapshot before tariff and spatial search.
    await session.commit()
    plan = await calculate_plan(
        session,
        inputs,
        strategy=batch.strategy,
        handover_costs=settings.shop_handover_kop.get(shop_id),
        trial_order_id=trial_order_id,
    )
    return plan, locked_ids


def plan_token(plan: PlanResult) -> str:
    payload = json.dumps(
        plan.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return sha256(payload.encode()).hexdigest()


async def _reviewed_plan(
    session: AsyncSession,
    shop_id: UUID,
    batch_id: UUID,
    request: ReviewedPlanRequest,
    trial_order_id: UUID | None = None,
) -> PlanResult:
    plan, _ = await calculate(
        session, shop_id, batch_id, request.revision, trial_order_id
    )
    if plan_token(plan) != request.token:
        raise BatchRevisionConflict
    return plan


async def _lock_order(
    session: AsyncSession, shop_id: UUID, batch_id: UUID, order_id: UUID
) -> ShopOrder:
    await lock_shop_for_batch_change(session, shop_id)
    order = await session.scalar(
        select(ShopOrder)
        .where(
            ShopOrder.id == order_id,
            ShopOrder.shop_id == shop_id,
            ShopOrder.current_batch_id == batch_id,
        )
        .with_for_update()
    )
    if order is None:
        raise BatchOrderNotFound
    return order


async def record_decision(
    session: AsyncSession,
    shop_id: UUID,
    author_id: UUID,
    batch_id: UUID,
    order_id: UUID,
    request: DecisionRequest,
) -> int:
    plan = await _reviewed_plan(session, shop_id, batch_id, request, order_id)
    option = (
        getattr(plan.trial, request.choice) if plan.trial and request.choice else None
    )
    if request.kind != "declined" and (option is None or not option.assignments):
        raise PlanningConflict
    order = await _lock_order(session, shop_id, batch_id, order_id)
    batch = await get_batch(
        session, shop_id, batch_id, revision=request.revision, lock=True
    )
    if not order.allow_alternatives or await active_route_lock(session, order_id):
        raise PlanningConflict
    last = await session.scalar(
        select(func.max(OrderDecision.number)).where(OrderDecision.order_id == order_id)
    )
    session.add(
        OrderDecision(
            order_id=order_id,
            batch_id=batch.id,
            author_id=author_id,
            kind=request.kind,
            number=(last or 0) + 1,
            packing_revision=order.packing_revision,
            option=option.model_dump(mode="json") if option else None,
        )
    )
    if option is not None:
        batch.revision += 1
    revision = batch.revision
    await session.commit()
    return revision


async def lock_route(
    session: AsyncSession,
    shop_id: UUID,
    author_id: UUID,
    batch_id: UUID,
    order_id: UUID,
    request: ReviewedPlanRequest,
) -> int:
    plan = await _reviewed_plan(session, shop_id, batch_id, request)
    proposed = next(
        (order for order in plan.orders if order.order_id == order_id), None
    )
    if proposed is None or not proposed.assignments:
        raise IncompletePlan
    order = await _lock_order(session, shop_id, batch_id, order_id)
    batch = await get_batch(
        session, shop_id, batch_id, revision=request.revision, lock=True
    )
    if await active_route_lock(session, order_id) is not None:
        raise PlanningConflict
    parcel_ids = set(
        await session.scalars(
            select(Parcel.id).where(
                Parcel.order_id == order.id,
                Parcel.active,
                Parcel.handed_over_at.is_(None),
            )
        )
    )
    if parcel_ids != {item.parcel_id for item in proposed.assignments}:
        raise IncompletePlan
    decision_id = await session.scalar(
        select(OrderDecision.id)
        .where(OrderDecision.order_id == order_id, OrderDecision.kind != "declined")
        .order_by(OrderDecision.number.desc())
        .limit(1)
    )
    session.add(
        RouteLock(
            shop_id=shop_id,
            order_id=order_id,
            batch_id=batch_id,
            author_id=author_id,
            decision_id=decision_id,
            packing_revision=order.packing_revision,
            assignments=[item.model_dump(mode="json") for item in proposed.assignments],
        )
    )
    batch.revision += 1
    revision = batch.revision
    await session.commit()
    return revision


async def release_route(
    session: AsyncSession, shop_id: UUID, batch_id: UUID, order_id: UUID, revision: int
) -> int:
    await _lock_order(session, shop_id, batch_id, order_id)
    batch = await get_batch(session, shop_id, batch_id, revision=revision, lock=True)
    lock = await active_route_lock(session, order_id)
    if lock is None:
        return batch.revision
    handed_over = await session.scalar(
        select(Parcel.id)
        .where(Parcel.order_id == order_id, Parcel.handed_over_at.is_not(None))
        .limit(1)
    )
    if handed_over is not None or await has_blocking_registrations(session, lock.id):
        raise PlanningConflict
    lock.released_at = datetime.now(UTC)
    batch.revision += 1
    new_revision = batch.revision
    await session.commit()
    return new_revision


async def list_versions(
    session: AsyncSession, shop_id: UUID, batch_id: UUID
) -> list[VersionSummary]:
    await get_batch(session, shop_id, batch_id)
    versions = await session.scalars(
        select(PlanVersion)
        .where(PlanVersion.batch_id == batch_id)
        .order_by(PlanVersion.revision.desc(), PlanVersion.created_at.desc())
    )
    return [
        VersionSummary(
            id=version.id, revision=version.revision, created_at=version.created_at
        )
        for version in versions
    ]


async def read_version(
    session: AsyncSession, shop_id: UUID, batch_id: UUID, version_id: UUID
) -> VersionDetail:
    await get_batch(session, shop_id, batch_id)
    version = await session.scalar(
        select(PlanVersion).where(
            PlanVersion.batch_id == batch_id, PlanVersion.id == version_id
        )
    )
    if version is None:
        raise PlanVersionNotFound
    cancelled = list(
        await session.scalars(
            select(ShopOrder.id).where(
                ShopOrder.shop_id == shop_id,
                ShopOrder.id.in_(
                    [UUID(order["order_id"]) for order in version.snapshot["orders"]]
                ),
                ShopOrder.state == "cancelled",
            )
        )
    )
    return VersionDetail(
        id=version.id,
        revision=version.revision,
        created_at=version.created_at,
        plan=version.snapshot,
        cancelled_order_ids=cancelled,
    )


async def confirm_plan(
    session: AsyncSession,
    shop_id: UUID,
    author_id: UUID,
    batch_id: UUID,
    request: ConfirmPlanRequest,
) -> VersionDetail:
    await get_batch(session, shop_id, batch_id)
    existing = await session.scalar(
        select(PlanVersion.id).where(
            PlanVersion.batch_id == batch_id,
            PlanVersion.revision == request.revision,
            PlanVersion.digest == request.token,
        )
    )
    if existing is not None:
        return await read_version(session, shop_id, batch_id, existing)
    plan = await _reviewed_plan(session, shop_id, batch_id, request)
    if not plan.orders or not plan.totals.complete:
        raise IncompletePlan
    if plan.coverage_warnings and not request.acknowledge_coverage:
        raise CoverageAcknowledgementRequired
    await lock_shop_for_batch_change(session, shop_id)
    await get_batch(session, shop_id, batch_id, revision=request.revision, lock=True)
    version = await session.scalar(
        select(PlanVersion).where(
            PlanVersion.batch_id == batch_id,
            PlanVersion.revision == request.revision,
            PlanVersion.digest == request.token,
        )
    )
    if version is None:
        version = PlanVersion(
            batch_id=batch_id,
            author_id=author_id,
            revision=request.revision,
            digest=request.token,
            snapshot=plan.model_dump(mode="json"),
        )
        session.add(version)
        await session.flush()
    result = await read_version(session, shop_id, batch_id, version.id)
    await session.commit()
    return result
