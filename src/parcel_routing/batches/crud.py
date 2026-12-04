from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.batch_planning.models import RouteLock
from parcel_routing.models import Batch, Parcel, PickupPoint, Shop, ShopOrder

from .schemas import (
    AddBatchOrders,
    BatchOrderItem,
    BatchPage,
    BatchParcelItem,
    BatchSnapshot,
    BatchSummary,
    ChangeBatchStrategy,
    CreateBatch,
)


class BatchNotFound(Exception):
    """The batch does not belong to the current shop."""


class BatchRevisionConflict(Exception):
    """The batch has changed since it was read."""


class BatchClosed(Exception):
    """The batch no longer accepts changes."""


class BatchOrderNotFound(Exception):
    """A requested order is unavailable in the current shop or batch."""


class OrderNotReady(Exception):
    """The whole order needs at least one measured box to join a batch."""


class OrderAlreadyInBatch(Exception):
    """An order cannot belong to a second batch."""


class OrderRouteLocked(Exception):
    """Release the route before returning an order to preparation."""


class OrderAlreadyHandedOver(Exception):
    """Handed-over boxes must stay in the order's history."""


async def lock_shop_for_batch_change(session: AsyncSession, shop_id: UUID) -> None:
    # Partner events acquire the same lock before taking order locks.
    await session.scalar(select(Shop.id).where(Shop.id == shop_id).with_for_update())


async def get_batch(
    session: AsyncSession,
    shop_id: UUID,
    batch_id: UUID,
    *,
    revision: int | None = None,
    lock: bool = False,
    read_lock: bool = False,
) -> Batch:
    query = select(Batch).where(Batch.id == batch_id, Batch.shop_id == shop_id)
    if lock or read_lock:
        query = query.with_for_update(read=read_lock).execution_options(
            populate_existing=True
        )
    batch = await session.scalar(query)
    if batch is None:
        raise BatchNotFound
    if revision is not None and batch.revision != revision:
        raise BatchRevisionConflict
    if lock and not batch.is_open:
        raise BatchClosed
    return batch


async def list_batches(session: AsyncSession, shop_id: UUID) -> BatchPage:
    rows = await session.execute(
        select(
            Batch.id,
            Batch.strategy,
            Batch.revision,
            func.count(ShopOrder.id).label("order_count"),
        )
        .outerjoin(ShopOrder, ShopOrder.current_batch_id == Batch.id)
        .where(Batch.shop_id == shop_id, Batch.is_open)
        .group_by(Batch.id)
        .order_by(Batch.created_at.desc(), Batch.id)
    )
    return BatchPage(
        items=[BatchSummary.model_validate(row) for row in rows.mappings()]
    )


async def _packing_by_order(
    session: AsyncSession, order_ids: Sequence[UUID]
) -> dict[UUID, list[Parcel]]:
    if not order_ids:
        return {}
    parcels = await session.scalars(
        select(Parcel)
        .where(Parcel.order_id.in_(order_ids), Parcel.active)
        .order_by(Parcel.number)
    )
    packing = {order_id: [] for order_id in order_ids}
    for parcel in parcels:
        packing[parcel.order_id].append(parcel)
    return packing


async def _snapshot(session: AsyncSession, batch: Batch) -> BatchSnapshot:
    rows = await session.execute(
        select(
            ShopOrder.id.label("order_id"),
            ShopOrder.external_order_id,
            ShopOrder.initial_pickup_point_id.label("pickup_point_id"),
            PickupPoint.address.label("pickup_point_address"),
            ShopOrder.delivery_payer,
            ShopOrder.allow_alternatives,
            ShopOrder.packing_revision,
        )
        .join(PickupPoint, ShopOrder.initial_pickup_point_id == PickupPoint.id)
        .where(ShopOrder.current_batch_id == batch.id)
        .order_by(ShopOrder.external_order_id, ShopOrder.id)
    )
    orders = rows.mappings().all()
    packing = await _packing_by_order(session, [row["order_id"] for row in orders])
    return BatchSnapshot(
        id=batch.id,
        strategy=batch.strategy,
        revision=batch.revision,
        order_count=len(orders),
        orders=[
            BatchOrderItem(
                **row,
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


async def read_batch(
    session: AsyncSession, shop_id: UUID, batch_id: UUID
) -> BatchSnapshot:
    batch = await get_batch(session, shop_id, batch_id, read_lock=True)
    return await _snapshot(session, batch)


async def _lock_orders(
    session: AsyncSession, shop_id: UUID, order_ids: Sequence[UUID]
) -> list[ShopOrder]:
    orders = list(
        await session.scalars(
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
    if len(orders) != len(order_ids):
        raise BatchOrderNotFound
    return orders


async def _attach_orders(
    session: AsyncSession, batch: Batch, orders: list[ShopOrder]
) -> BatchSnapshot:
    to_attach = [order for order in orders if order.current_batch_id != batch.id]
    if any(order.current_batch_id is not None for order in to_attach):
        raise OrderAlreadyInBatch
    packing = await _packing_by_order(session, [order.id for order in to_attach])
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
    return await _save_snapshot(session, batch)


async def _save_snapshot(session: AsyncSession, batch: Batch) -> BatchSnapshot:
    await session.flush()
    result = await _snapshot(session, batch)
    await session.commit()
    return result


async def create_batch(
    session: AsyncSession, shop_id: UUID, request: CreateBatch
) -> BatchSnapshot:
    await lock_shop_for_batch_change(session, shop_id)
    orders = await _lock_orders(session, shop_id, request.order_ids)
    batch = Batch(shop_id=shop_id, strategy=request.strategy)
    session.add(batch)
    await session.flush()
    return await _attach_orders(session, batch, orders)


async def add_orders(
    session: AsyncSession, shop_id: UUID, batch_id: UUID, request: AddBatchOrders
) -> BatchSnapshot:
    await lock_shop_for_batch_change(session, shop_id)
    orders = await _lock_orders(session, shop_id, request.order_ids)
    batch = await get_batch(
        session, shop_id, batch_id, revision=request.revision, lock=True
    )
    return await _attach_orders(session, batch, orders)


async def change_strategy(
    session: AsyncSession, shop_id: UUID, batch_id: UUID, request: ChangeBatchStrategy
) -> BatchSnapshot:
    await lock_shop_for_batch_change(session, shop_id)
    batch = await get_batch(
        session, shop_id, batch_id, revision=request.revision, lock=True
    )
    if batch.strategy != request.strategy:
        batch.strategy = request.strategy
        batch.revision += 1
    return await _save_snapshot(session, batch)


async def detach_order(
    session: AsyncSession,
    order: ShopOrder,
    *,
    revision: int | None = None,
    cancelled: bool = False,
) -> Batch:
    """Detach an order inside a transaction that already locked the shop and order."""
    if order.current_batch_id is None:
        raise BatchOrderNotFound
    batch = await get_batch(
        session,
        order.shop_id,
        order.current_batch_id,
        revision=revision,
        lock=True,
    )
    if not cancelled and await session.scalar(
        select(Parcel.id)
        .where(
            Parcel.order_id == order.id,
            Parcel.active,
            Parcel.handed_over_at.is_not(None),
        )
        .limit(1)
    ):
        raise OrderAlreadyHandedOver
    if not cancelled and await session.scalar(
        select(RouteLock.id).where(
            RouteLock.order_id == order.id, RouteLock.released_at.is_(None)
        )
    ):
        raise OrderRouteLocked
    order.current_batch_id = None
    batch.revision += 1
    return batch


async def remove_order(
    session: AsyncSession,
    shop_id: UUID,
    batch_id: UUID,
    order_id: UUID,
    revision: int,
) -> BatchSnapshot:
    await lock_shop_for_batch_change(session, shop_id)
    (order,) = await _lock_orders(session, shop_id, [order_id])
    if order.current_batch_id != batch_id:
        raise BatchOrderNotFound
    batch = await detach_order(session, order, revision=revision)
    return await _save_snapshot(session, batch)
