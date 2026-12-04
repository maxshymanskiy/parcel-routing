from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.models import PickupPoint, Shop, ShopOrder

from .schemas import DeliveryDraftCreate, DeliveryDraftReceipt

DRAFT_LIFETIME = timedelta(minutes=30)


class DeliverySelectionUnavailable(Exception):
    """The shop or pickup point cannot be used for a delivery draft."""


async def create_delivery_draft(
    session: AsyncSession, selection: DeliveryDraftCreate
) -> DeliveryDraftReceipt:
    async with session.begin():
        shop_id = await session.scalar(
            select(Shop.id)
            .where(Shop.id == selection.shop_id, Shop.access_enabled)
            .with_for_update(read=True)
        )
        if shop_id is None:
            raise DeliverySelectionUnavailable

        pickup_point_id = await session.scalar(
            select(PickupPoint.id)
            .where(PickupPoint.id == selection.pickup_point_id, PickupPoint.active)
            .with_for_update(read=True)
        )
        if pickup_point_id is None:
            raise DeliverySelectionUnavailable

        delivery_id = uuid4()
        expires_at = datetime.now(UTC) + DRAFT_LIFETIME
        session.add(
            ShopOrder(
                shop_id=shop_id,
                delivery_id=delivery_id,
                initial_pickup_point_id=pickup_point_id,
                draft_expires_at=expires_at,
            )
        )
        return DeliveryDraftReceipt(delivery_id=delivery_id, expires_at=expires_at)
