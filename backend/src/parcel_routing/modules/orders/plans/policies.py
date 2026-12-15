"""What the planner is told about an order of a batch.

Turns an order row, its working parcels, the buyer's latest decision and the active route
lock into an :class:`OrderInput`. A decision made for an older packing of the order is
passed on as needing revalidation instead of being applied.
"""

from collections.abc import Sequence

from sqlalchemy import RowMapping

from parcel_routing.modules.planning.schemas import (
    Assignment,
    OrderInput,
    ParcelInput,
    TrialOption,
)

from ..models import Parcel
from .models import OrderDecision, RouteLock


def order_input(
    order: RowMapping,
    parcels: Sequence[Parcel],
    decision: OrderDecision | None,
    lock: RouteLock | None,
) -> OrderInput:
    """Planner input for one order; handed-over parcels are left out.

    An approval lets the planner use the chosen points or the buyer's own point; a
    required point restricts it to the chosen ones; a split option fixes the point of
    each parcel.
    """
    measurements = tuple(
        ParcelInput.model_validate(parcel, from_attributes=True)
        for parcel in parcels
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
            approved_points = tuple(dict.fromkeys((order["pickup_point_id"], *points)))
        approved_price = option.customer_kop
        approved_days = option.days
    return OrderInput(
        id=order["order_id"],
        external_order_id=order["external_order_id"],
        initial_point_id=order["pickup_point_id"],
        payer=order["delivery_payer"],
        allow_alternatives=order["allow_alternatives"],
        parcels=measurements,
        allowed_point_ids=approved_points,
        required_point_by_parcel=assignment_points,
        approved_customer_kop=approved_price,
        approved_days=approved_days,
        decision_needs_revalidation=(
            decision is not None
            and decision.packing_revision != order["packing_revision"]
        ),
        locked_assignments=tuple(
            Assignment.model_validate(item) for item in lock.assignments
        )
        if lock
        else (),
    )
