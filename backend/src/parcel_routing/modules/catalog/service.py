"""Pickup-point reads for the listing and for other modules.

Other modules call the module-level functions with their own session, so reads
share their transaction and snapshot.
"""

from collections.abc import Collection, Mapping, Sequence
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from . import repository
from .schemas import (
    ParcelMeasurements,
    PickupPointItem,
    PickupPointPage,
    PickupPointQuery,
    Point,
    PointDetails,
    PointSearch,
)


class CatalogService:
    """The public pickup-point listing."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_pickup_points(self, filters: PickupPointQuery) -> PickupPointPage:
        """One page of active points; ``next_offset`` is ``None`` on the last page."""
        rows = await repository.fetch_pickup_points(self.session, filters)
        return PickupPointPage(
            items=[
                PickupPointItem.model_validate(row) for row in rows[: filters.limit]
            ],
            next_offset=(
                filters.offset + filters.limit if len(rows) > filters.limit else None
            ),
        )


async def is_active_point(
    session: AsyncSession, point_id: UUID, *, lock: bool = False
) -> bool:
    """Whether the point exists and is active; ``lock`` holds a shared row lock."""
    return (
        await repository.fetch_active_point_id(session, point_id, lock=lock) is not None
    )


async def point_addresses(
    session: AsyncSession, point_ids: Collection[UUID]
) -> dict[UUID, str | None]:
    rows = await repository.fetch_point_addresses(session, point_ids)
    return {row["id"]: row["address"] for row in rows}


async def point_details(
    session: AsyncSession, point_ids: Collection[UUID]
) -> dict[UUID, PointDetails]:
    rows = await repository.fetch_point_details(session, point_ids)
    return {row["id"]: PointDetails(**row) for row in rows}


async def load_points(
    session: AsyncSession,
    *,
    origin_id: UUID,
    requested_ids: set[UUID],
    nearby_for: Sequence[ParcelMeasurements] = (),
    radius_m: int | None = None,
) -> dict[UUID, Point]:
    """Candidate points for one search, keyed by point ID."""
    points = await load_candidate_points(
        session,
        {origin_id: PointSearch(origin_id, requested_ids, nearby_for, radius_m)},
    )
    return points.get(origin_id, {})


async def load_candidate_points(
    session: AsyncSession, searches: Mapping[UUID, PointSearch]
) -> dict[UUID, dict[UUID, Point]]:
    """Candidate points of many searches, keyed by search ID and then point ID."""
    groups: dict[UUID, dict[UUID, Point]] = {}
    for row in await repository.fetch_candidate_points(session, searches):
        values = dict(row)
        order_id = values.pop("order_id")
        point = Point(**values)
        groups.setdefault(order_id, {})[point.id] = point
    return groups
