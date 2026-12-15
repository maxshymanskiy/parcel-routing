"""Database reads and writes of orders, boxes and packing lists.

:class:`OrderRepository` holds the queries behind :class:`~.service.OrderService`.
Methods named ``lock_*`` take row locks, so they belong in a transaction. The
work queues are keyed by order state, batch membership and box handover.
"""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import RowMapping, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Batch, OrderItem, Parcel, ShopOrder
from .plans.models import OrderDecision, RouteLock
from .schemas import OrderLine, WorkQueue


class OrderRepository:
    """Queries for orders and their boxes."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def queue_rows(
        self, shop_id: UUID, *, limit: int, offset: int, state: WorkQueue
    ) -> Sequence[RowMapping]:
        """One page of orders in a work queue, with ``limit + 1`` rows read.

        ``accepted`` and ``preparing`` are orders outside any batch. ``batched``
        and ``sent`` are orders in a batch, split by whether every active box
        is handed over; the newest shipments come first.
        """
        query = (
            select(
                ShopOrder.id.label("order_id"),
                ShopOrder.external_order_id,
                ShopOrder.initial_pickup_point_id.label("pickup_point_id"),
                ShopOrder.delivery_payer,
                ShopOrder.allow_alternatives,
            )
            .where(
                ShopOrder.shop_id == shop_id,
                ShopOrder.initial_pickup_point_id.is_not(None),
            )
            .order_by(ShopOrder.external_order_id, ShopOrder.id)
            .offset(offset)
            .limit(limit + 1)
        )
        if state in ("batched", "sent"):
            counts = (
                select(
                    Parcel.order_id,
                    func.count().label("parcel_count"),
                    func.count(Parcel.handed_over_at).label("handed_over_count"),
                    func.max(Parcel.handed_over_at).label("sent_at"),
                )
                .where(Parcel.active)
                .group_by(Parcel.order_id)
                .subquery()
            )
            query = (
                query.add_columns(
                    ShopOrder.current_batch_id.label("batch_id"),
                    counts.c.parcel_count,
                    counts.c.handed_over_count,
                )
                .join(counts, ShopOrder.id == counts.c.order_id)
                .where(
                    ShopOrder.state == "preparing",
                    ShopOrder.current_batch_id.is_not(None),
                )
            )
            ready_count = counts.c.handed_over_count
            total_count = counts.c.parcel_count
            query = query.where(
                ready_count == total_count
                if state == "sent"
                else ready_count < total_count
            )
            if state == "sent":
                # The newest shipments come first.
                query = query.order_by(None).order_by(
                    counts.c.sent_at.desc(), ShopOrder.external_order_id, ShopOrder.id
                )
            return (await self.session.execute(query)).mappings().all()

        if state == "preparing":
            packing = (
                select(
                    func.count().label("parcel_count"),
                    func.count(Parcel.weight_g).label("weighed_count"),
                )
                .where(Parcel.active, Parcel.order_id == ShopOrder.id)
                .correlate(ShopOrder)
                .lateral()
            )
            query = query.join(packing, true()).add_columns(
                packing.c.parcel_count,
                (
                    (packing.c.parcel_count > 0)
                    & (packing.c.parcel_count == packing.c.weighed_count)
                ).label("ready_for_batch"),
            )
        query = query.where(
            ShopOrder.state == state, ShopOrder.current_batch_id.is_(None)
        )
        return (await self.session.execute(query)).mappings().all()

    async def sent_parcels(self, order_ids: Sequence[UUID]) -> list[Parcel]:
        parcels = await self.session.scalars(
            select(Parcel)
            .where(Parcel.order_id.in_(order_ids), Parcel.active)
            .order_by(Parcel.order_id, Parcel.number)
        )
        return list(parcels)

    async def active_route_locks(self, order_ids: Sequence[UUID]) -> list[RouteLock]:
        locks = await self.session.scalars(
            select(RouteLock).where(
                RouteLock.order_id.in_(order_ids), RouteLock.released_at.is_(None)
            )
        )
        return list(locks)

    async def agreed_options(self, order_ids: Sequence[UUID]) -> list[OrderDecision]:
        """The latest buyer agreement per order, as the planner applies it."""
        decisions = await self.session.scalars(
            select(OrderDecision)
            .where(
                OrderDecision.order_id.in_(order_ids), OrderDecision.kind != "declined"
            )
            .distinct(OrderDecision.order_id)
            .order_by(OrderDecision.order_id, OrderDecision.number.desc())
        )
        return list(decisions)

    async def batch_dates(self, batch_ids: Sequence[UUID]) -> dict[UUID, datetime]:
        rows = await self.session.execute(
            select(Batch.id, Batch.created_at).where(Batch.id.in_(batch_ids))
        )
        return dict(rows.tuples().all())

    async def lock_work_order(
        self, shop_id: UUID, order_id: UUID, *, read: bool = False
    ) -> ShopOrder | None:
        """Lock an order of the shop that is not a draft (shared with ``read``)."""
        return await self.session.scalar(
            select(ShopOrder)
            .where(
                ShopOrder.id == order_id,
                ShopOrder.shop_id == shop_id,
                ShopOrder.state != "draft",
            )
            .with_for_update(read=read)
        )

    async def current_parcels(self, order_id: UUID) -> list[Parcel]:
        parcels = await self.session.scalars(
            select(Parcel)
            .where(Parcel.order_id == order_id, Parcel.active)
            .order_by(Parcel.number)
        )
        return list(parcels)

    async def lock_by_reference(
        self, shop_id: UUID, external_order_id: str
    ) -> ShopOrder | None:
        """Lock the shop's order by the number the shop gave it."""
        return await self.session.scalar(
            select(ShopOrder)
            .where(
                ShopOrder.shop_id == shop_id,
                ShopOrder.external_order_id == external_order_id,
            )
            .with_for_update()
        )

    async def lock_live_draft(
        self, shop_id: UUID, delivery_id: str
    ) -> ShopOrder | None:
        """Lock the draft with this selection id if it has not expired.

        A ``delivery_id`` that is not a UUID matches nothing.
        """
        try:
            identifier = UUID(delivery_id)
        except ValueError:
            return None
        return await self.session.scalar(
            select(ShopOrder)
            .where(
                ShopOrder.shop_id == shop_id,
                ShopOrder.delivery_id == identifier,
                ShopOrder.state == "draft",
                ShopOrder.draft_expires_at > func.clock_timestamp(),
            )
            .with_for_update()
        )

    async def contact(self, shop_id: UUID, order_id: UUID) -> bytes | None:
        return await self.session.scalar(
            select(ShopOrder.contact_ciphertext).where(
                ShopOrder.id == order_id, ShopOrder.shop_id == shop_id
            )
        )

    def add(self, order: ShopOrder) -> None:
        self.session.add(order)

    def add_lines(self, order_id: UUID, lines: Sequence[OrderLine]) -> None:
        self.session.add_all(
            OrderItem(
                order_id=order_id,
                position=position,
                name=line.name,
                quantity=line.quantity,
                unit_price_kop=line.unit_price_kop,
            )
            for position, line in enumerate(lines, start=1)
        )

    async def delete_draft(self, draft: ShopOrder) -> None:
        await self.session.delete(draft)
        await self.session.flush()

    async def replace_parcels(
        self, current: Sequence[Parcel], replacement: Sequence[Parcel]
    ) -> None:
        """Retire the ``current`` boxes and insert ``replacement`` in their place."""
        for row in current:
            row.active = False
        # Release any current numbers before inserting rows that use them.
        await self.session.flush()
        self.session.add_all(replacement)
        await self.session.flush()


async def order_lines(
    session: AsyncSession, order_ids: Sequence[UUID]
) -> dict[UUID, list[OrderLine]]:
    """Packing lists of several orders, in the order the shop submitted them."""
    lines: dict[UUID, list[OrderLine]] = {order_id: [] for order_id in order_ids}
    if not order_ids:
        return lines
    rows = await session.scalars(
        select(OrderItem)
        .where(OrderItem.order_id.in_(order_ids))
        .order_by(OrderItem.order_id, OrderItem.position)
    )
    for row in rows:
        lines[row.order_id].append(
            OrderLine(
                name=row.name, quantity=row.quantity, unit_price_kop=row.unit_price_kop
            )
        )
    return lines
