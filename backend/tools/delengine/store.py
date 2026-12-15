"""Writing a validated snapshot into the catalog."""

from uuid import UUID

from sqlalchemy import or_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.core.database import violated_constraint
from parcel_routing.modules.catalog.models import Carrier
from parcel_routing.modules.catalog.repository import upsert_points

from .snapshot import CarrierSnapshot, Snapshot, SnapshotError


async def _resolve_carrier(session: AsyncSession, carrier: CarrierSnapshot) -> UUID:
    """Find or create the carrier and bind it to its DelEngine company.

    A carrier already bound to a different company, or a company already bound to
    another carrier, is a conflict and fails the import.
    """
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
        if violated_constraint(error) == "uq_carrier_delengine_company_id":
            raise SnapshotError(conflict) from error
        raise
    if carrier_id is None:
        raise SnapshotError(conflict)
    return carrier_id


async def import_snapshot(session: AsyncSession, snapshot: Snapshot) -> int:
    """Import one snapshot in the caller's transaction; return the changed points."""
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
