from collections.abc import Mapping, Sequence
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.modules.catalog.schemas import PointSearch
from parcel_routing.modules.catalog.service import load_candidate_points

from .schemas import OrderInput, PlanResult, Strategy
from .service import calculate_plan, point_selection
from .tariffs import TariffCatalog, demo_tariffs, quote_parcel
from .trial import EXTENDED_RADIUS_M, allow_preview


async def calculate_catalog_plan(
    session: AsyncSession,
    orders: Sequence[OrderInput],
    *,
    strategy: Strategy = "MIN_COST",
    handover_costs: Mapping[str, int] | None = None,
    trial_order_id: UUID | None = None,
    tariffs: TariffCatalog | None = None,
) -> PlanResult:
    searches = {}
    for order in orders:
        if order.locked_assignments or not order.parcels:
            continue
        allowed, changed = point_selection(order)
        nearby = order.id == trial_order_id and allow_preview(order, revalidate=changed)
        searches[order.id] = PointSearch(
            order.initial_point_id,
            allowed,
            nearby_for=order.parcels if nearby else (),
            radius_m=EXTENDED_RADIUS_M if nearby else None,
        )
    points = await load_candidate_points(session, searches)
    return calculate_plan(
        orders,
        points,
        strategy=strategy,
        handover_costs=handover_costs,
        trial_order_id=trial_order_id,
        tariffs=tariffs,
    )


async def initial_pickup_tariffs(
    session: AsyncSession,
    orders: Sequence[OrderInput],
    *,
    handover_costs: Mapping[str, int] | None = None,
) -> dict[UUID, int | None]:
    tariffs = demo_tariffs()
    fees = tariffs.handover_costs if handover_costs is None else handover_costs
    points = await load_candidate_points(
        session,
        {order.id: PointSearch(order.initial_point_id, ()) for order in orders},
    )
    totals = {}
    for order in orders:
        point = points.get(order.id, {}).get(order.initial_point_id)
        amounts = []
        if point is not None:
            for parcel in order.parcels:
                offers, _ = quote_parcel(point, parcel, tariffs, fees)
                if not offers:
                    break
                amounts.append(min(offer.price_kop for offer in offers))
        totals[order.id] = (
            sum(amounts) if amounts and len(amounts) == len(order.parcels) else None
        )
    return totals
