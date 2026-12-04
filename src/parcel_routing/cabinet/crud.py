from uuid import UUID

from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.models import (
    Parcel,
    PickupPoint,
    Shop,
    ShopMember,
    ShopOrder,
    StaffAccount,
)

from .schemas import (
    NewOrderItem,
    NewOrderPage,
    PackingSnapshot,
    PackingUpdate,
    ParcelItem,
    ParcelMeasurements,
    WorkQueue,
)


class WorkOrderNotFound(Exception):
    """The requested purchase is not visible in this shop."""


class OrderNotInPreparation(Exception):
    """The current order state does not allow this packing operation."""


class PackingRevisionConflict(Exception):
    """The saved set of parcels has changed since it was read."""


class InvalidCurrentParcel(Exception):
    """A submitted parcel ID is foreign, inactive, or repeated."""


async def find_active_shop(session: AsyncSession, account_id: UUID) -> UUID | None:
    return await session.scalar(
        select(ShopMember.shop_id)
        .join(Shop)
        .where(
            ShopMember.account_id == account_id,
            ShopMember.active,
            Shop.access_enabled,
        )
    )


class StaffUserDatabase(SQLAlchemyUserDatabase[StaffAccount, UUID]):
    async def get_by_email(self, email: str) -> StaffAccount | None:
        # FastAPI Users passes the OAuth2 username to this adapter's lookup.
        account = await self.session.scalar(
            select(StaffAccount).where(StaffAccount.login == email)
        )
        if account is None or await find_active_shop(self.session, account.id) is None:
            return None
        return account


async def list_new_orders(
    session: AsyncSession, shop_id: UUID, *, limit: int, offset: int, state: WorkQueue
) -> NewOrderPage:
    result = await session.execute(
        select(
            ShopOrder.id.label("order_id"),
            ShopOrder.external_order_id,
            ShopOrder.initial_pickup_point_id.label("pickup_point_id"),
            PickupPoint.address.label("pickup_point_address"),
            ShopOrder.delivery_payer,
            ShopOrder.allow_alternatives,
        )
        .join(PickupPoint, ShopOrder.initial_pickup_point_id == PickupPoint.id)
        .where(ShopOrder.shop_id == shop_id, ShopOrder.state == state)
        .order_by(ShopOrder.external_order_id, ShopOrder.id)
        .offset(offset)
        .limit(limit + 1)
    )
    rows = result.mappings().all()
    return NewOrderPage(
        items=[NewOrderItem.model_validate(row) for row in rows[:limit]],
        next_offset=offset + limit if len(rows) > limit else None,
    )


async def _lock_work_order(
    session: AsyncSession, shop_id: UUID, order_id: UUID, *, read: bool = False
) -> ShopOrder:
    order = await session.scalar(
        select(ShopOrder)
        .where(
            ShopOrder.id == order_id,
            ShopOrder.shop_id == shop_id,
            ShopOrder.state != "draft",
        )
        .with_for_update(read=read)
    )
    if order is None:
        raise WorkOrderNotFound
    return order


async def _current_parcels(session: AsyncSession, order_id: UUID) -> list[Parcel]:
    parcels = await session.scalars(
        select(Parcel)
        .where(Parcel.order_id == order_id, Parcel.active)
        .order_by(Parcel.number)
    )
    return list(parcels)


def _measurements(parcel: Parcel) -> ParcelMeasurements:
    return ParcelMeasurements(
        weight_g=parcel.weight_g,
        length_mm=parcel.length_mm,
        width_mm=parcel.width_mm,
        height_mm=parcel.height_mm,
    )


def _snapshot(order: ShopOrder, parcels: list[Parcel]) -> PackingSnapshot:
    return PackingSnapshot(
        order_id=order.id,
        packing_revision=order.packing_revision,
        parcels=[
            ParcelItem(
                id=parcel.id, number=parcel.number, **_measurements(parcel).model_dump()
            )
            for parcel in parcels
        ],
    )


async def start_preparation(
    session: AsyncSession, shop_id: UUID, order_id: UUID
) -> PackingSnapshot:
    order = await _lock_work_order(session, shop_id, order_id)
    if order.state not in ("accepted", "preparing"):
        raise OrderNotInPreparation

    order.state = "preparing"
    result = _snapshot(order, await _current_parcels(session, order.id))
    await session.commit()
    return result


async def get_packing(
    session: AsyncSession, shop_id: UUID, order_id: UUID
) -> PackingSnapshot:
    order = await _lock_work_order(session, shop_id, order_id, read=True)
    if order.state != "preparing":
        raise OrderNotInPreparation
    return _snapshot(order, await _current_parcels(session, order.id))


async def save_packing(
    session: AsyncSession, shop_id: UUID, order_id: UUID, update: PackingUpdate
) -> PackingSnapshot:
    order = await _lock_work_order(session, shop_id, order_id)
    if order.state != "preparing":
        raise OrderNotInPreparation
    if order.packing_revision != update.packing_revision:
        raise PackingRevisionConflict

    current = await _current_parcels(session, order.id)
    remaining = {parcel.id: parcel for parcel in current}
    result_parcels: list[Parcel] = []
    new_parcels: list[Parcel] = []
    retired_parcels: list[Parcel] = []
    for number, change in enumerate(update.parcels, start=1):
        measurements = change.model_dump(exclude={"id"})
        if change.id is not None:
            parcel = remaining.pop(change.id, None)
            if parcel is None:
                raise InvalidCurrentParcel
            if (
                parcel.number == number
                and _measurements(parcel).model_dump() == measurements
            ):
                result_parcels.append(parcel)
                continue
            retired_parcels.append(parcel)
        replacement = Parcel(order_id=order.id, number=number, **measurements)
        result_parcels.append(replacement)
        new_parcels.append(replacement)

    if remaining or new_parcels:
        for parcel in [*retired_parcels, *remaining.values()]:
            parcel.active = False
        # Release any current numbers before inserting their replacement rows.
        await session.flush()
        session.add_all(new_parcels)
        order.packing_revision += 1
        await session.flush()

    result = _snapshot(order, result_parcels)
    await session.commit()
    return result
