from itertools import batched
from uuid import UUID

from geoalchemy2.elements import WKTElement
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.delengine.snapshot import CarrierSnapshot, Snapshot, SnapshotError
from parcel_routing.models import Carrier, PickupPoint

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


async def import_snapshot(session: AsyncSession, snapshot: Snapshot) -> int:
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
