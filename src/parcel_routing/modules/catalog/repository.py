from collections.abc import Collection, Sequence
from itertools import batched
from uuid import UUID

from geoalchemy2 import Geometry
from geoalchemy2.elements import WKTElement
from sqlalchemy import RowMapping, and_, cast, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Carrier, PickupPoint
from .schemas import ParcelMeasurements, PickupPointQuery
from .snapshot import CarrierSnapshot, Snapshot, SnapshotError


async def fetch_pickup_points(
    session: AsyncSession, filters: PickupPointQuery
) -> Sequence[RowMapping]:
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
    return (await session.execute(statement)).mappings().all()


async def fetch_nearby_points(
    session: AsyncSession,
    *,
    origin_id: UUID,
    requested_ids: set[UUID],
    nearby_for: Sequence[ParcelMeasurements],
    radius_m: int | None,
) -> Sequence[RowMapping]:
    origin = (
        select(PickupPoint.location)
        .where(PickupPoint.id == origin_id)
        .scalar_subquery()
    )
    distance = func.ST_Distance(PickupPoint.location, origin)
    requested = PickupPoint.id.in_(requested_ids | {origin_id})
    if nearby_for and radius_m is not None:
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
            func.ST_DWithin(PickupPoint.location, origin, radius_m),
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
    return (await session.execute(query)).mappings().all()


async def fetch_active_point_id(
    session: AsyncSession, point_id: UUID, *, lock: bool
) -> UUID | None:
    query = select(PickupPoint.id).where(PickupPoint.id == point_id, PickupPoint.active)
    if lock:
        query = query.with_for_update(read=True)
    return await session.scalar(query)


async def fetch_point_details(
    session: AsyncSession, point_ids: Collection[UUID]
) -> Sequence[RowMapping]:
    if not point_ids:
        return ()
    query = select(
        PickupPoint.id,
        PickupPoint.external_id,
        PickupPoint.point_type,
        PickupPoint.address,
    ).where(PickupPoint.id.in_(point_ids))
    return (await session.execute(query)).mappings().all()


async def fetch_point_addresses(
    session: AsyncSession, point_ids: Collection[UUID]
) -> Sequence[RowMapping]:
    if not point_ids:
        return ()
    query = select(PickupPoint.id, PickupPoint.address).where(
        PickupPoint.id.in_(point_ids)
    )
    return (await session.execute(query)).mappings().all()


POINT_BATCH_SIZE = 500


async def _resolve_carrier(session: AsyncSession, carrier: CarrierSnapshot) -> UUID:
    create = (
        insert(Carrier)
        .values(
            adapter_code=carrier.adapter_code, delengine_company_id=carrier.company_id
        )
        .on_conflict_do_nothing()
        .returning(Carrier.id)
    )
    carrier_id = (await session.execute(create)).scalar_one_or_none()
    if carrier_id is None:
        # The insert also handles concurrent creation under either unique key.
        carrier_id = await session.scalar(
            select(Carrier.id).where(
                Carrier.adapter_code == carrier.adapter_code,
                Carrier.delengine_company_id == carrier.company_id,
            )
        )
    if carrier_id is None:
        raise SnapshotError(
            f"Conflicting DelEngine company mapping for {carrier.adapter_code}"
        )
    return carrier_id


def _location(coordinates: tuple[float, float] | None) -> WKTElement | None:
    if coordinates is None:
        return None
    longitude, latitude = coordinates
    return WKTElement(f"POINT({longitude} {latitude})", srid=4326)


async def write_snapshot(session: AsyncSession, snapshot: Snapshot) -> int:
    """Write the snapshot in the caller's transaction and count changed points."""
    changed = 0
    # Use a consistent lock order for overlapping imports.
    for carrier in sorted(snapshot.carriers, key=lambda carrier: carrier.adapter_code):
        carrier_id = await _resolve_carrier(session, carrier)
        points = sorted(carrier.points, key=lambda point: point.external_id)
        for batch in batched(points, POINT_BATCH_SIZE):
            create = insert(PickupPoint).values(
                [
                    {
                        "carrier_id": carrier_id,
                        "source": "delengine",
                        "external_id": point.external_id,
                        "city_katottg": snapshot.city_katottg,
                        "point_type": point.point_type,
                        "number": point.number,
                        "address": point.address,
                        "active": point.active,
                        "location": _location(point.coordinates),
                        "max_weight_g": point.max_weight_g,
                        "snapshot_at": snapshot.captured_at,
                    }
                    for point in batch
                ]
            )
            incoming = create.excluded
            upsert = create.on_conflict_do_update(
                constraint="uq_pickup_point_source_id",
                set_={
                    "city_katottg": incoming.city_katottg,
                    "point_type": incoming.point_type,
                    "number": incoming.number,
                    "address": incoming.address,
                    "active": incoming.active,
                    "location": incoming.location,
                    "max_weight_g": incoming.max_weight_g,
                    "snapshot_at": incoming.snapshot_at,
                },
                where=incoming.snapshot_at > PickupPoint.snapshot_at,
            ).returning(PickupPoint.id)
            changed += len((await session.scalars(upsert)).all())
    return changed
