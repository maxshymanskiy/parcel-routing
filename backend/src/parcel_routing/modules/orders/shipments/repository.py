"""Queries for shipment registrations and the locked orders they belong to.

Functions with ``lock`` or ``for_update`` take row locks, so concurrent requests for the same
registration wait for each other.
"""

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.modules.orders.models import Parcel, ShopOrder
from parcel_routing.modules.orders.plans.models import RouteLock

from .models import ShipmentRegistration


async def has_blocking_registrations(session: AsyncSession, lock_id: UUID) -> bool:
    """Whether the route lock has a registration that is active or may exist at the carrier."""
    result = await session.scalar(
        select(ShipmentRegistration.id)
        .where(
            ShipmentRegistration.route_lock_id == lock_id,
            ShipmentRegistration.status.in_(("pending", "unknown", "issued")),
        )
        .limit(1)
    )
    return result is not None


async def locked_orders(
    session: AsyncSession, shop_id: UUID, batch_id: UUID
) -> list[tuple[RouteLock, ShopOrder]]:
    """Orders of the batch being prepared, each with its current route lock, by order number."""
    rows = await session.execute(
        select(RouteLock, ShopOrder)
        .join(ShopOrder, ShopOrder.id == RouteLock.order_id)
        .where(
            ShopOrder.shop_id == shop_id,
            ShopOrder.state == "preparing",
            ShopOrder.current_batch_id == batch_id,
            RouteLock.shop_id == shop_id,
            RouteLock.batch_id == batch_id,
            RouteLock.released_at.is_(None),
            RouteLock.packing_revision == ShopOrder.packing_revision,
        )
        .order_by(ShopOrder.external_order_id, ShopOrder.id)
    )
    return [(route_lock, order) for route_lock, order in rows.tuples()]


async def count_batch_orders(
    session: AsyncSession, shop_id: UUID, batch_id: UUID
) -> int:
    return (
        await session.scalar(
            select(func.count())
            .select_from(ShopOrder)
            .where(ShopOrder.shop_id == shop_id, ShopOrder.current_batch_id == batch_id)
        )
        or 0
    )


async def registrations_in_batch(
    session: AsyncSession, shop_id: UUID, batch_id: UUID, *, lock: bool = False
) -> list[ShipmentRegistration]:
    query = (
        select(ShipmentRegistration)
        .where(
            ShipmentRegistration.shop_id == shop_id,
            ShipmentRegistration.batch_id == batch_id,
        )
        .order_by(ShipmentRegistration.created_at, ShipmentRegistration.id)
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return list(await session.scalars(query))


async def order_numbers(
    session: AsyncSession, shop_id: UUID, order_ids: Iterable[UUID]
) -> dict[UUID, str | None]:
    rows = await session.execute(
        select(ShopOrder.id, ShopOrder.external_order_id).where(
            ShopOrder.id.in_(order_ids), ShopOrder.shop_id == shop_id
        )
    )
    return dict(rows.tuples().all())


async def get_registration_for_update(
    session: AsyncSession, registration_id: UUID
) -> ShipmentRegistration:
    return (
        await session.scalars(
            select(ShipmentRegistration)
            .where(ShipmentRegistration.id == registration_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).one()


async def pending_parcel_ids(
    session: AsyncSession, order_ids: Iterable[UUID]
) -> set[UUID]:
    """Active parcels of the orders that have not been handed over yet."""
    return set(
        await session.scalars(
            select(Parcel.id).where(
                Parcel.order_id.in_(order_ids),
                Parcel.active,
                Parcel.handed_over_at.is_(None),
            )
        )
    )


async def registration_eligibility(
    session: AsyncSession, registration: ShipmentRegistration
) -> bool:
    """Whether the registration still matches a current route lock and has all parcels pending."""
    order = await session.scalar(
        select(ShopOrder.id)
        .join(RouteLock, RouteLock.order_id == ShopOrder.id)
        .where(
            ShopOrder.id == registration.order_id,
            ShopOrder.shop_id == registration.shop_id,
            ShopOrder.current_batch_id == registration.batch_id,
            ShopOrder.state == "preparing",
            RouteLock.id == registration.route_lock_id,
            RouteLock.released_at.is_(None),
            RouteLock.packing_revision == ShopOrder.packing_revision,
        )
    )
    if order is None:
        return False
    return set(registration.parcel_ids) <= await pending_parcel_ids(
        session, [registration.order_id]
    )
