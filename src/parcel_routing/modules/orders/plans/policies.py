from parcel_routing.modules.planning.schemas import (
    Assignment,
    OrderInput,
    ParcelInput,
    TrialOption,
)

from ..batches.schemas import BatchOrderItem
from .models import OrderDecision, RouteLock


def order_input(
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
