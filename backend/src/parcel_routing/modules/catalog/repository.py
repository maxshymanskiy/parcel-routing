"""SQL for pickup points: the listing, planning candidates and snapshot upserts.

Locations are stored as PostGIS geography and read back as latitude and longitude.
"""

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from itertools import batched
from uuid import UUID

from geoalchemy2 import Geometry
from geoalchemy2.elements import WKTElement
from sqlalchemy import UUID as SqlUUID
from sqlalchemy import (
    RowMapping,
    and_,
    cast,
    func,
    literal,
    or_,
    select,
    union_all,
)
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.ext.asyncio import AsyncSession

from .imports import ImportedPoint
from .models import Carrier, PickupPoint
from .schemas import PickupPointQuery, PointSearch

POINT_BATCH_SIZE = 500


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


def _point_columns(distance):
    return (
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


def _nearby_query(order_id: UUID, search: PointSearch, radius_m: int):
    """Points for one search: requested ones, plus those near the origin that fit.

    The fit-to-parcel filter is applied only if every parcel states at least one
    measurement. A parcel with none matches any point, so the filter is dropped.
    """
    origin_id = search.origin_id
    nearby_for = search.nearby_for
    origin = (
        select(PickupPoint.location)
        .where(PickupPoint.id == origin_id)
        .scalar_subquery()
    )
    distance = func.ST_Distance(PickupPoint.location, origin)
    requested = PickupPoint.id.in_(set(search.requested_ids) | {origin_id})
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
    return (
        select(
            literal(order_id, type_=SqlUUID).label("order_id"),
            *_point_columns(distance),
        )
        .join(Carrier)
        .where(requested)
    )


async def fetch_candidate_points(
    session: AsyncSession, searches: Mapping[UUID, PointSearch]
) -> Sequence[RowMapping]:
    """Load the candidates for a whole plan in one database snapshot.

    Searches with a radius become one nearby query each. The rest are combined into
    one query over an unnested list of order, origin and point IDs. Rows come back
    ordered by order, then distance from the origin (unknown last).
    """
    pairs = []
    queries = []
    for order_id, search in searches.items():
        if search.nearby_for and search.radius_m is not None:
            queries.append(_nearby_query(order_id, search, search.radius_m))
        else:
            pairs.extend(
                (order_id, search.origin_id, point_id)
                for point_id in set(search.requested_ids) | {search.origin_id}
            )
    if pairs:
        order_ids, origin_ids, point_ids = zip(*pairs, strict=True)
        uuid_array = ARRAY(SqlUUID)
        selected = (
            func.unnest(
                literal(list(order_ids), type_=uuid_array),
                literal(list(origin_ids), type_=uuid_array),
                literal(list(point_ids), type_=uuid_array),
            )
            .table_valued("order_id", "origin_id", "point_id")
            .render_derived(name="requested_points")
        )
        origin = PickupPoint.__table__.alias("origin_point")
        distance = func.ST_Distance(PickupPoint.location, origin.c.location)
        queries.append(
            select(selected.c.order_id, *_point_columns(distance))
            .select_from(selected)
            .join(PickupPoint, PickupPoint.id == selected.c.point_id)
            .join(Carrier, PickupPoint.carrier_id == Carrier.id)
            .outerjoin(origin, origin.c.id == selected.c.origin_id)
        )
    if not queries:
        return ()
    candidates = union_all(*queries).subquery()
    query = select(candidates).order_by(
        candidates.c.order_id, candidates.c.distance_m.nulls_last(), candidates.c.id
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
    location = cast(PickupPoint.location, Geometry())
    query = (
        select(
            PickupPoint.id,
            PickupPoint.external_id,
            PickupPoint.point_type,
            PickupPoint.address,
            PickupPoint.active,
            Carrier.adapter_code.label("carrier_code"),
            func.ST_Y(location).label("latitude"),
            func.ST_X(location).label("longitude"),
        )
        .join(Carrier)
        .where(PickupPoint.id.in_(point_ids))
    )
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


def _location(coordinates: tuple[float, float] | None) -> WKTElement | None:
    if coordinates is None:
        return None
    longitude, latitude = coordinates
    return WKTElement(f"POINT({longitude} {latitude})", srid=4326)


async def upsert_points(
    session: AsyncSession,
    points: Sequence[ImportedPoint],
    *,
    source: str,
    carrier_id: UUID,
    city_katottg: str,
    captured_at: datetime,
) -> int:
    """Write newer records and return the number of changed points.

    A stored point is replaced only if the snapshot is newer than the one it came
    from, so importing an older snapshot later changes nothing.
    """
    changed = 0
    ordered = sorted(points, key=lambda point: point.external_id)
    for batch in batched(ordered, POINT_BATCH_SIZE):
        create = insert(PickupPoint).values(
            [
                {
                    "carrier_id": carrier_id,
                    "source": source,
                    "external_id": point.external_id,
                    "city_katottg": city_katottg,
                    "point_type": point.point_type,
                    "number": point.number,
                    "address": point.address,
                    "active": point.active,
                    "location": _location(point.coordinates),
                    "max_weight_g": point.max_weight_g,
                    "snapshot_at": captured_at,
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
