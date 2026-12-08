from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import RowMapping, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Batch, Parcel, ShopOrder
from ..plans.models import RouteLock


class BatchRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def find(
        self, shop_id: UUID, batch_id: UUID, *, lock: bool, read_lock: bool
    ) -> Batch | None:
        query = select(Batch).where(Batch.id == batch_id, Batch.shop_id == shop_id)
        if lock or read_lock:
            query = query.with_for_update(read=read_lock).execution_options(
                populate_existing=True
            )
        return await self.session.scalar(query)

    async def list_open(self, shop_id: UUID) -> Sequence[RowMapping]:
        rows = await self.session.execute(
            select(
                Batch.id,
                Batch.strategy,
                Batch.revision,
                Batch.created_at,
                func.count(ShopOrder.id).label("order_count"),
            )
            .outerjoin(ShopOrder, ShopOrder.current_batch_id == Batch.id)
            .where(Batch.shop_id == shop_id, Batch.is_open)
            .group_by(Batch.id)
            .order_by(Batch.created_at.desc(), Batch.id)
        )
        return rows.mappings().all()

    async def packing_by_order(
        self, order_ids: Sequence[UUID]
    ) -> dict[UUID, list[Parcel]]:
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
        orders = list(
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
        return orders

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
