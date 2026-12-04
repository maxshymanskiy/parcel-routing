from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.models import Carrier, PickupPoint

from .schemas import ParcelInput

NEARBY_RADIUS_M = 500
EXTENDED_RADIUS_M = 1_000


@dataclass(frozen=True, slots=True)
class Point:
    id: UUID
    carrier_code: str
    point_type: str
    address: str | None = None
    active: bool = True
    distance_m: float | None = None
    max_weight_g: int | None = None
    max_length_mm: int | None = None
    max_width_mm: int | None = None
    max_height_mm: int | None = None


async def load_points(
    session: AsyncSession,
    *,
    origin_id: UUID,
    requested_ids: set[UUID],
    nearby_for: Sequence[ParcelInput] = (),
) -> dict[UUID, Point]:
    origin = (
        select(PickupPoint.location)
        .where(PickupPoint.id == origin_id)
        .scalar_subquery()
    )
    distance = func.ST_Distance(PickupPoint.location, origin)
    requested = PickupPoint.id.in_(requested_ids | {origin_id})
    if nearby_for:
        fields = (
            ("weight_g", PickupPoint.max_weight_g),
            ("length_mm", PickupPoint.max_length_mm),
            ("width_mm", PickupPoint.max_width_mm),
            ("height_mm", PickupPoint.max_height_mm),
        )
        parcel_filters = []
        for parcel in nearby_for:
            limits = [
                or_(limit.is_(None), limit >= value)
                for name, limit in fields
                if (value := getattr(parcel, name)) is not None
            ]
            if not limits:
                break
            parcel_filters.append(and_(*limits))
        nearby = [
            PickupPoint.active,
            PickupPoint.location.is_not(None),
            func.ST_DWithin(PickupPoint.location, origin, EXTENDED_RADIUS_M),
        ]
        if len(parcel_filters) == len(nearby_for):
            nearby.append(or_(*parcel_filters))
        requested = or_(requested, and_(*nearby))
    query = (
        select(
            PickupPoint.id,
            Carrier.adapter_code.label("carrier_code"),
            PickupPoint.point_type,
            PickupPoint.address,
            PickupPoint.active,
            distance.label("distance_m"),
            PickupPoint.max_weight_g,
            PickupPoint.max_length_mm,
            PickupPoint.max_width_mm,
            PickupPoint.max_height_mm,
        )
        .join(Carrier)
        .where(requested)
        .order_by(distance.nulls_last(), PickupPoint.id)
    )
    rows = (await session.execute(query)).mappings()
    return {row["id"]: Point(**row) for row in rows}
