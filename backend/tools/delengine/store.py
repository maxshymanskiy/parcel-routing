from uuid import UUID

from sqlalchemy import or_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.modules.catalog.models import Carrier
from parcel_routing.modules.catalog.repository import upsert_points

from .snapshot import CarrierSnapshot, Snapshot, SnapshotError


async def _resolve_carrier(session: AsyncSession, carrier: CarrierSnapshot) -> UUID:
    create = insert(Carrier).values(
        adapter_code=carrier.adapter_code, delengine_company_id=carrier.company_id
    )
    bind = create.on_conflict_do_update(
        index_elements=[Carrier.adapter_code],
        set_={"delengine_company_id": carrier.company_id},
        where=or_(
            Carrier.delengine_company_id.is_(None),
            Carrier.delengine_company_id == carrier.company_id,
        ),
    ).returning(Carrier.id)
    conflict = f"Conflicting DelEngine company mapping for {carrier.adapter_code}"
    try:
        carrier_id = await session.scalar(bind)
    except IntegrityError as error:
        if getattr(getattr(error.orig, "diag", None), "constraint_name", None) == (
            "uq_carrier_delengine_company_id"
        ):
            raise SnapshotError(conflict) from error
        raise
    if carrier_id is None:
        raise SnapshotError(conflict)
    return carrier_id


async def import_snapshot(session: AsyncSession, snapshot: Snapshot) -> int:
    """Import one snapshot in the caller's transaction."""
    changed = 0
    # Keep the lock order stable when concurrent snapshots overlap.
    for carrier in sorted(snapshot.carriers, key=lambda carrier: carrier.adapter_code):
        carrier_id = await _resolve_carrier(session, carrier)
        changed += await upsert_points(
            session,
            carrier.points,
            source="delengine",
            carrier_id=carrier_id,
            city_katottg=snapshot.city_katottg,
            captured_at=snapshot.captured_at,
        )
    return changed
