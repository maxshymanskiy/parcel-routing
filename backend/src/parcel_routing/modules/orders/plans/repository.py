"""Stored buyer decisions, route locks and plan versions of batches.

Rows are read for the planner and written by :class:`BatchPlanService`. Every function
is a single query; the caller owns the transaction.
"""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Parcel, ShopOrder
from .models import OrderDecision, PlanVersion, RouteLock


class PlanRepository:
    """Queries for buyer decisions, route locks and stored plan versions."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def latest_decisions(
        self, order_ids: Sequence[UUID]
    ) -> dict[UUID, OrderDecision]:
        """The newest approval or required point per order; refusals are ignored."""
        decisions = await self.session.scalars(
            select(OrderDecision)
            .where(
                OrderDecision.order_id.in_(order_ids), OrderDecision.kind != "declined"
            )
            .distinct(OrderDecision.order_id)
            .order_by(OrderDecision.order_id, OrderDecision.number.desc())
        )
        return {decision.order_id: decision for decision in decisions}

    async def declined_orders(self, order_ids: Sequence[UUID]) -> set[UUID]:
        """Orders whose most recent decision is a buyer's refusal."""
        latest = await self.session.execute(
            select(OrderDecision.order_id, OrderDecision.kind)
            .where(OrderDecision.order_id.in_(order_ids))
            .distinct(OrderDecision.order_id)
            .order_by(OrderDecision.order_id, OrderDecision.number.desc())
        )
        return {order_id for order_id, kind in latest if kind == "declined"}

    async def last_decision_number(self, order_id: UUID) -> int:
        last = await self.session.scalar(
            select(func.max(OrderDecision.number)).where(
                OrderDecision.order_id == order_id
            )
        )
        return last or 0

    async def active_locks(self, batch_id: UUID) -> dict[UUID, RouteLock]:
        locks = await self.session.scalars(
            select(RouteLock).where(
                RouteLock.batch_id == batch_id, RouteLock.released_at.is_(None)
            )
        )
        return {lock.order_id: lock for lock in locks}

    async def active_lock(self, order_id: UUID) -> RouteLock | None:
        return await self.session.scalar(
            select(RouteLock).where(
                RouteLock.order_id == order_id, RouteLock.released_at.is_(None)
            )
        )

    async def working_parcel_ids(self, order_id: UUID) -> set[UUID]:
        return set(
            await self.session.scalars(
                select(Parcel.id).where(
                    Parcel.order_id == order_id,
                    Parcel.active,
                    Parcel.handed_over_at.is_(None),
                )
            )
        )

    async def find_version(
        self, batch_id: UUID, version_id: UUID
    ) -> PlanVersion | None:
        return await self.session.scalar(
            select(PlanVersion).where(
                PlanVersion.batch_id == batch_id, PlanVersion.id == version_id
            )
        )

    async def version_for_review(
        self, batch_id: UUID, revision: int, token: str
    ) -> PlanVersion | None:
        return await self.session.scalar(
            select(PlanVersion).where(
                PlanVersion.batch_id == batch_id,
                PlanVersion.revision == revision,
                PlanVersion.digest == token,
            )
        )

    async def list_versions(self, batch_id: UUID) -> Sequence[PlanVersion]:
        rows = await self.session.scalars(
            select(PlanVersion)
            .where(PlanVersion.batch_id == batch_id)
            .order_by(PlanVersion.revision.desc(), PlanVersion.created_at.desc())
        )
        return rows.all()

    async def cancelled_order_ids(
        self, shop_id: UUID, order_ids: Sequence[UUID]
    ) -> list[UUID]:
        return list(
            await self.session.scalars(
                select(ShopOrder.id).where(
                    ShopOrder.shop_id == shop_id,
                    ShopOrder.id.in_(order_ids),
                    ShopOrder.state == "cancelled",
                )
            )
        )
