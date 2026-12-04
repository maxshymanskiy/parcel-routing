from hmac import compare_digest
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.batches.crud import detach_order
from parcel_routing.models import Shop, ShopOrder

from .protection import OrderDataProtection
from .schemas import OrderReceipt, OrderStatus, OrderSubmission


class UnknownShopKey(Exception):
    """An enabled shop key is required."""


class DeliverySelectionUnavailable(Exception):
    """The delivery selection cannot be consumed by this shop."""


class OrderConflict(Exception):
    """The external number already belongs to a different submission."""


class OrderProtectionUnavailable(Exception):
    """Order data protection is not configured."""


async def _lock_shop(session: AsyncSession, key_hash: str) -> UUID:
    # Serialize purchase events for a shop, including events with no order row yet.
    shop_id = await session.scalar(
        select(Shop.id)
        .where(Shop.integration_key_hash == key_hash, Shop.access_enabled)
        .with_for_update()
    )
    if shop_id is None:
        raise UnknownShopKey
    return shop_id


async def _find_order(
    session: AsyncSession, shop_id: UUID, external_order_id: str
) -> ShopOrder | None:
    return await session.scalar(
        select(ShopOrder)
        .where(
            ShopOrder.shop_id == shop_id,
            ShopOrder.external_order_id == external_order_id,
        )
        .with_for_update()
    )


async def _find_live_draft(
    session: AsyncSession, shop_id: UUID, delivery_id: str
) -> ShopOrder | None:
    try:
        identifier = UUID(delivery_id)
    except ValueError:
        return None
    return await session.scalar(
        select(ShopOrder)
        .where(
            ShopOrder.shop_id == shop_id,
            ShopOrder.delivery_id == identifier,
            ShopOrder.state == "draft",
            ShopOrder.draft_expires_at > func.clock_timestamp(),
        )
        .with_for_update()
    )


def _receipt(order: ShopOrder) -> OrderReceipt:
    status = (
        OrderStatus.CANCELLED if order.state == "cancelled" else OrderStatus.ACCEPTED
    )
    return OrderReceipt(order_id=str(order.id), status=status)


async def _absorb_selection(
    session: AsyncSession, cancelled_order: ShopOrder, draft: ShopOrder
) -> None:
    delivery_id = draft.delivery_id
    point_id = draft.initial_pickup_point_id
    expires_at = draft.draft_expires_at
    await session.delete(draft)
    await session.flush()
    cancelled_order.delivery_id = delivery_id
    cancelled_order.initial_pickup_point_id = point_id
    cancelled_order.draft_expires_at = expires_at


async def submit_order(
    session: AsyncSession,
    key_hash: str,
    submission: OrderSubmission,
    protection: OrderDataProtection | None,
) -> tuple[OrderReceipt, bool]:
    async with session.begin():
        shop_id = await _lock_shop(session, key_hash)
        order = await _find_order(session, shop_id, submission.external_order_id)
        if (
            order is not None
            and order.state == "cancelled"
            and order.submission_fingerprint is None
        ):
            if order.delivery_id is None:
                draft = await _find_live_draft(session, shop_id, submission.delivery_id)
                if draft is not None:
                    await _absorb_selection(session, order, draft)
            return _receipt(order), False

        if protection is None:
            raise OrderProtectionUnavailable
        fingerprint = protection.fingerprint(shop_id, submission)
        if order is not None:
            original = order.submission_fingerprint
            if original is None or not compare_digest(original, fingerprint):
                raise OrderConflict
            return _receipt(order), False

        draft = await _find_live_draft(session, shop_id, submission.delivery_id)
        if draft is None:
            raise DeliverySelectionUnavailable
        draft.state = "accepted"
        draft.external_order_id = submission.external_order_id
        draft.delivery_payer = submission.delivery_payer.value
        draft.allow_alternatives = submission.allow_alternatives
        draft.contact_ciphertext = protection.encrypt_contact(submission.contact)
        draft.submission_fingerprint = fingerprint
        return _receipt(draft), True


async def cancel_order(
    session: AsyncSession, key_hash: str, external_order_id: str
) -> OrderReceipt:
    async with session.begin():
        shop_id = await _lock_shop(session, key_hash)
        order = await _find_order(session, shop_id, external_order_id)
        if order is None:
            order = ShopOrder(
                shop_id=shop_id, external_order_id=external_order_id, state="cancelled"
            )
            session.add(order)
            await session.flush()
        else:
            if order.current_batch_id is not None:
                await detach_order(session, order, cancelled=True)
            order.state = "cancelled"
        return _receipt(order)
