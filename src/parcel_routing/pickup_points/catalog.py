from geoalchemy2 import Geometry
from sqlalchemy import cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.models import Carrier, PickupPoint

from .schemas import PickupPointItem, PickupPointPage, PickupPointQuery


async def list_pickup_points(
    session: AsyncSession, filters: PickupPointQuery
) -> PickupPointPage:
    location = cast(PickupPoint.location, Geometry())
    statement = (
        select(
            PickupPoint.id,
            Carrier.adapter_code.label("carrier_code"),
            PickupPoint.point_type,
            PickupPoint.number,
            PickupPoint.address,
            func.ST_Y(location).label("latitude"),
            func.ST_X(location).label("longitude"),
        )
        .join(Carrier)
        .where(PickupPoint.active, PickupPoint.city_katottg == filters.city_katottg)
    )
    if filters.carrier_code is not None:
        statement = statement.where(Carrier.adapter_code == filters.carrier_code)
    if filters.point_type is not None:
        statement = statement.where(PickupPoint.point_type == filters.point_type)
    if filters.q is not None:
        statement = statement.where(
            or_(
                PickupPoint.number.icontains(filters.q, autoescape=True),
                PickupPoint.address.icontains(filters.q, autoescape=True),
            )
        )

    statement = (
        statement.order_by(
            Carrier.adapter_code, PickupPoint.number.nulls_last(), PickupPoint.id
        )
        .offset(filters.offset)
        .limit(filters.limit + 1)
    )
    rows = (await session.execute(statement)).mappings().all()
    return PickupPointPage(
        items=[PickupPointItem.model_validate(row) for row in rows[: filters.limit]],
        next_offset=(
            filters.offset + filters.limit if len(rows) > filters.limit else None
        ),
    )
