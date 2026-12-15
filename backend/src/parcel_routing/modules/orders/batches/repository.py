"""Database queries for batches and their orders.

A batch holds the orders whose ``current_batch_id`` points at it. Queries here only read
or lock rows; changing a batch and committing is up to :mod:`.service`.
"""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import ColumnElement, RowMapping, ScalarSelect, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Batch, Parcel, ShopOrder
from ..plans.models import RouteLock


class BatchRepository:
    """Queries for batches and the orders and parcels in them."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def find(
        self, shop_id: UUID, batch_id: UUID, *, lock: bool, read_lock: bool
    ) -> Batch | None:
        """The shop's batch; ``lock`` takes a write lock and ``read_lock`` a shared one."""
        query = select(Batch).where(Batch.id == batch_id, Batch.shop_id == shop_id)
        if lock or read_lock:
            query = query.with_for_update(read=read_lock).execution_options(
                populate_existing=True
            )
        return await self.session.scalar(query)

    async def list_open(self, shop_id: UUID) -> Sequence[RowMapping]:
        """Open batches of the shop, newest first, with order and parcel counts."""
        in_batch = ShopOrder.current_batch_id == Batch.id

        def orders(*where: ColumnElement[bool]) -> ScalarSelect[int]:
            return (
                select(func.count(ShopOrder.id))
                .where(in_batch, *where)
                .correlate(Batch)
                .scalar_subquery()
            )

        def parcels(*where: ColumnElement[bool]) -> ScalarSelect[int]:
            return (
                select(func.count(Parcel.id))
                .join(ShopOrder, Parcel.order_id == ShopOrder.id)
                .where(in_batch, Parcel.active, *where)
                .correlate(Batch)
                .scalar_subquery()
            )

        locked = exists().where(
            RouteLock.order_id == ShopOrder.id, RouteLock.released_at.is_(None)
        )
        rows = await self.session.execute(
            select(
                Batch.id,
                Batch.strategy,
                Batch.revision,
                Batch.created_at,
                orders().label("order_count"),
                orders(locked).label("locked_count"),
                parcels().label("parcel_count"),
                parcels(Parcel.handed_over_at.is_not(None)).label("handed_over_count"),
            )
            .where(Batch.shop_id == shop_id, Batch.is_open)
            .order_by(Batch.created_at.desc(), Batch.id)
        )
        return rows.mappings().all()

    async def numbers(self, shop_id: UUID) -> dict[UUID, int]:
        """Stable batch numbers: the position among every batch of the shop by creation."""
        ids = await self.session.scalars(
            select(Batch.id)
            .where(Batch.shop_id == shop_id)
            .order_by(Batch.created_at, Batch.id)
        )
        return {batch_id: number for number, batch_id in enumerate(ids, start=1)}

    async def is_shipped(self, batch_id: UUID) -> bool:
        """True when the batch has orders and the carrier took every active box."""
        boxes = await self.session.execute(
            select(
                func.count(Parcel.id),
                func.count(Parcel.id).filter(Parcel.handed_over_at.is_(None)),
            )
            .join(ShopOrder, Parcel.order_id == ShopOrder.id)
            .where(ShopOrder.current_batch_id == batch_id, Parcel.active)
        )
        total, pending = boxes.one()
        return total > 0 and pending == 0

    async def packing_by_order(
        self, order_ids: Sequence[UUID]
    ) -> dict[UUID, list[Parcel]]:
        """Active parcels of each order by number; every order has a key, maybe empty."""
        if not order_ids:
            return {}
        parcels = await self.session.scalars(
            select(Parcel)
            .where(Parcel.order_id.in_(order_ids), Parcel.active)
            .order_by(Parcel.number)
        )
        packing = {order_id: [] for order_id in order_ids}
        for parcel in parcels:
            packing[parcel.order_id].append(parcel)
        return packing

    async def list_orders(self, batch_id: UUID) -> Sequence[RowMapping]:
        """Orders currently in the batch, by external order number."""
        rows = await self.session.execute(
            select(
                ShopOrder.id.label("order_id"),
                ShopOrder.external_order_id,
                ShopOrder.initial_pickup_point_id.label("pickup_point_id"),
                ShopOrder.delivery_payer,
                ShopOrder.allow_alternatives,
                ShopOrder.packing_revision,
            )
            .where(ShopOrder.current_batch_id == batch_id)
            .order_by(ShopOrder.external_order_id, ShopOrder.id)
        )
        return rows.mappings().all()

    async def lock_orders(
        self, shop_id: UUID, order_ids: Sequence[UUID]
    ) -> list[ShopOrder]:
        """Lock the shop's non-draft orders among ``order_ids``, in id order."""
        return list(
            await self.session.scalars(
                select(ShopOrder)
                .where(
                    ShopOrder.shop_id == shop_id,
                    ShopOrder.id.in_(order_ids),
                    ShopOrder.state != "draft",
                )
                .order_by(ShopOrder.id)
                .with_for_update()
            )
        )

    async def has_handover(self, order_id: UUID) -> bool:
        return (
            await self.session.scalar(
                select(Parcel.id)
                .where(
                    Parcel.order_id == order_id,
                    Parcel.active,
                    Parcel.handed_over_at.is_not(None),
                )
                .limit(1)
            )
            is not None
        )

    async def has_locked_route(self, order_id: UUID) -> bool:
        return (
            await self.session.scalar(
                select(RouteLock.id).where(
                    RouteLock.order_id == order_id, RouteLock.released_at.is_(None)
                )
            )
            is not None
        )
