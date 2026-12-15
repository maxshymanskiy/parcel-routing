"""Batches of shop orders that are planned and shipped together.

A batch is created from orders that already have measured parcels. Orders can be added,
removed or re-planned under a different strategy while the batch is open. Every change
bumps the batch ``revision``, so a plan or a screen based on an older state is refused
with ``BatchRevisionConflict``. Batch numbers are not stored: they are the order of
creation within the shop.
"""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.modules.auth.service import AuthService
from parcel_routing.modules.catalog.service import point_addresses

from ..models import Batch, ShopOrder
from ..repository import order_lines
from .exceptions import (
    BatchClosed,
    BatchNotFound,
    BatchOrderNotFound,
    BatchRevisionConflict,
    OrderAlreadyHandedOver,
    OrderAlreadyInBatch,
    OrderNotReady,
    OrderRouteLocked,
)
from .repository import BatchRepository
from .schemas import (
    AddBatchOrders,
    BatchListItem,
    BatchOrderItem,
    BatchPage,
    BatchParcelItem,
    BatchSnapshot,
    ChangeBatchStrategy,
    CreateBatch,
)


async def get_batch(
    session: AsyncSession,
    shop_id: UUID,
    batch_id: UUID,
    *,
    revision: int | None = None,
    lock: bool = False,
    read_lock: bool = False,
    allow_closed: bool = False,
) -> Batch:
    """The shop's batch, or an error.

    With ``revision`` the batch must still be at that revision. A batch taken with
    ``lock`` must be open unless ``allow_closed`` is set.
    """
    batch = await BatchRepository(session).find(
        shop_id, batch_id, lock=lock, read_lock=read_lock
    )
    if batch is None:
        raise BatchNotFound
    if revision is not None and batch.revision != revision:
        raise BatchRevisionConflict
    if lock and not batch.is_open and not allow_closed:
        raise BatchClosed
    return batch


class BatchService:
    """Creating batches and moving orders in and out of them.

    Every method that returns a snapshot commits the transaction first. Each change of
    the batch content raises its ``revision``, which makes stale plans visible.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = BatchRepository(session)
        self.auth = AuthService(session)

    async def list_batches(self, shop_id: UUID) -> BatchPage:
        rows = await self.repository.list_open(shop_id)
        numbers = await self.repository.numbers(shop_id)
        return BatchPage(
            items=[
                BatchListItem.model_validate({**row, "number": numbers[row["id"]]})
                for row in rows
            ]
        )

    async def close_if_shipped(self, batch: Batch) -> None:
        """Close the batch once the carrier took every box; it then leaves the open list."""
        if batch.is_open and await self.repository.is_shipped(batch.id):
            batch.is_open = False

    async def _snapshot(self, batch: Batch) -> BatchSnapshot:
        orders = await self.repository.list_orders(batch.id)
        packing = await self.repository.packing_by_order(
            [row["order_id"] for row in orders]
        )
        addresses = await point_addresses(
            self.session, {row["pickup_point_id"] for row in orders}
        )
        lines = await order_lines(self.session, [row["order_id"] for row in orders])
        numbers = await self.repository.numbers(batch.shop_id)
        return BatchSnapshot(
            id=batch.id,
            number=numbers[batch.id],
            is_open=batch.is_open,
            strategy=batch.strategy,
            revision=batch.revision,
            created_at=batch.created_at,
            order_count=len(orders),
            orders=[
                BatchOrderItem(
                    **row,
                    pickup_point_address=addresses.get(row["pickup_point_id"]),
                    items=lines[row["order_id"]],
                    parcels=[
                        BatchParcelItem(
                            id=parcel.id,
                            number=parcel.number,
                            weight_g=parcel.weight_g,
                            length_mm=parcel.length_mm,
                            width_mm=parcel.width_mm,
                            height_mm=parcel.height_mm,
                            handed_over_at=parcel.handed_over_at,
                        )
                        for parcel in packing[row["order_id"]]
                    ],
                )
                for row in orders
            ],
        )

    async def read_batch(self, shop_id: UUID, batch_id: UUID) -> BatchSnapshot:
        batch = await get_batch(self.session, shop_id, batch_id, read_lock=True)
        return await self._snapshot(batch)

    async def _lock_orders(
        self, shop_id: UUID, order_ids: Sequence[UUID]
    ) -> list[ShopOrder]:
        orders = await self.repository.lock_orders(shop_id, order_ids)
        if len(orders) != len(order_ids):
            raise BatchOrderNotFound
        return orders

    async def _attach_orders(
        self, batch: Batch, orders: list[ShopOrder]
    ) -> BatchSnapshot:
        """Add measured, preparing orders that are free (or already in ``batch``)."""
        to_attach = [order for order in orders if order.current_batch_id != batch.id]
        if any(order.current_batch_id is not None for order in to_attach):
            raise OrderAlreadyInBatch
        packing = await self.repository.packing_by_order(
            [order.id for order in to_attach]
        )
        if any(
            order.state != "preparing"
            or not packing[order.id]
            or any(parcel.weight_g is None for parcel in packing[order.id])
            for order in to_attach
        ):
            raise OrderNotReady
        for order in to_attach:
            order.current_batch_id = batch.id
        if to_attach:
            batch.revision += 1
        return await self._save_snapshot(batch)

    async def _save_snapshot(self, batch: Batch) -> BatchSnapshot:
        """Flush pending changes, read the batch back and commit."""
        await self.session.flush()
        result = await self._snapshot(batch)
        await self.session.commit()
        return result

    async def create_batch(self, shop_id: UUID, request: CreateBatch) -> BatchSnapshot:
        await self.auth.lock_shop_for_changes(shop_id)
        orders = await self._lock_orders(shop_id, request.order_ids)
        batch = Batch(shop_id=shop_id, strategy=request.strategy)
        self.session.add(batch)
        await self.session.flush()
        return await self._attach_orders(batch, orders)

    async def add_orders(
        self, shop_id: UUID, batch_id: UUID, request: AddBatchOrders
    ) -> BatchSnapshot:
        await self.auth.lock_shop_for_changes(shop_id)
        orders = await self._lock_orders(shop_id, request.order_ids)
        batch = await get_batch(
            self.session, shop_id, batch_id, revision=request.revision, lock=True
        )
        return await self._attach_orders(batch, orders)

    async def change_strategy(
        self, shop_id: UUID, batch_id: UUID, request: ChangeBatchStrategy
    ) -> BatchSnapshot:
        await self.auth.lock_shop_for_changes(shop_id)
        batch = await get_batch(
            self.session, shop_id, batch_id, revision=request.revision, lock=True
        )
        if batch.strategy != request.strategy:
            batch.strategy = request.strategy
            batch.revision += 1
        return await self._save_snapshot(batch)

    async def detach_order(
        self,
        order: ShopOrder,
        *,
        revision: int | None = None,
        cancelled: bool = False,
    ) -> Batch:
        """Detach an order inside a transaction that already locked the shop and order."""
        if order.current_batch_id is None:
            raise BatchOrderNotFound
        batch = await get_batch(
            self.session,
            order.shop_id,
            order.current_batch_id,
            revision=revision,
            lock=True,
            allow_closed=cancelled,
        )
        if not cancelled and await self.repository.has_handover(order.id):
            raise OrderAlreadyHandedOver
        if not cancelled and await self.repository.has_locked_route(order.id):
            raise OrderRouteLocked
        order.current_batch_id = None
        batch.revision += 1
        await self.session.flush()
        await self.close_if_shipped(batch)
        return batch

    async def remove_order(
        self,
        shop_id: UUID,
        batch_id: UUID,
        order_id: UUID,
        revision: int,
    ) -> BatchSnapshot:
        await self.auth.lock_shop_for_changes(shop_id)
        (order,) = await self._lock_orders(shop_id, [order_id])
        if order.current_batch_id != batch_id:
            raise BatchOrderNotFound
        batch = await self.detach_order(order, revision=revision)
        return await self._save_snapshot(batch)
