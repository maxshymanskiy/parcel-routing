from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.modules.catalog.snapshot import POINT_BATCH_SIZE as POINT_BATCH_SIZE

from .snapshot import Snapshot


async def import_snapshot(session: AsyncSession, snapshot: Snapshot) -> int:
    """Write the validated DelEngine snapshot in the caller's transaction."""
    from parcel_routing.modules.catalog.service import import_snapshot as write_snapshot

    return await write_snapshot(session, snapshot)
