"""What happens to a shop's purchases, from delivery draft to handover.

:class:`OrderService` is the core of the order flow. It turns a buyer's pickup
point selection into a draft, accepts or cancels the shop's purchase on the
partner API, and runs the manager's work queues: packing, batching and handing
the boxes over to the carrier. Orders belong to one shop, and every operation
that changes one first locks the shop or the order row.

Operations that open their own transaction (``session.begin()``) are the
partner-facing ones. The cabinet operations run in the session's implicit
transaction and commit at the end, after the result is built.
"""

from datetime import UTC, datetime, timedelta
from hmac import compare_digest
from typing import Any
from uuid import UUID, uuid4

from cryptography.fernet import InvalidToken
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.modules.auth.service import AuthService
from parcel_routing.modules.catalog.service import (
    is_active_point,
    point_addresses,
    point_details,
)

from .batches.exceptions import BatchRevisionConflict
from .batches.service import BatchService, get_batch
from .exceptions import (
    DeliverySelectionUnavailable,
    DraftSelectionUnavailable,
    InvalidHandoverParcel,
    OrderConflict,
    OrderContactNotFound,
    OrderContactUnavailable,
    OrderNotInPreparation,
    OrderNotReadyForHandover,
    OrderProtectionUnavailable,
    PackingRevisionConflict,
    WorkOrderNotFound,
)
from .models import ShopOrder
from .policies import compare_packing, packing_snapshot
from .protection import OrderDataProtection
from .repository import OrderRepository, order_lines
from .schemas import (
    DeliveryDraftCreate,
    DeliveryDraftReceipt,
    HandoverProgress,
    HandoverUpdate,
    NewOrderItem,
    NewOrderPage,
    OrderContact,
    OrderReceipt,
    OrderStatus,
    OrderSubmission,
    PackingSnapshot,
    PackingUpdate,
    PreparingOrderItem,
    PreparingOrderPage,
    SentOrderItem,
    SentOrderPage,
    SentParcelItem,
    TransferOrderItem,
    TransferOrderPage,
    WorkQueue,
)

#: How long a buyer has to finish the order after choosing a pickup point.
DRAFT_LIFETIME = timedelta(minutes=30)


#: The page and item schema of each work queue whose rows need no extra data.
_QUEUE_PAGES = {
    "accepted": (NewOrderPage, NewOrderItem),
    "preparing": (PreparingOrderPage, PreparingOrderItem),
    "batched": (TransferOrderPage, TransferOrderItem),
}


def _receipt(order: ShopOrder) -> OrderReceipt:
    """What the partner is told about an order: only its id and whether it stands."""
    status = (
        OrderStatus.CANCELLED if order.state == "cancelled" else OrderStatus.ACCEPTED
    )
    return OrderReceipt(order_id=str(order.id), status=status)


class OrderService:
    """Operations on purchases, for the partner API and the cabinet."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repository = OrderRepository(session)
        self.batches = BatchService(session)
        self.auth = AuthService(session)

    async def list_work_orders(
        self, shop_id: UUID, *, limit: int, offset: int, state: WorkQueue
    ) -> NewOrderPage | PreparingOrderPage | TransferOrderPage | SentOrderPage:
        """One page of the shop's orders in the work queue ``state``.

        The page type follows the queue. ``next_offset`` is ``None`` on the
        last page, which is found by reading one row more than ``limit``.
        """
        rows = await self.repository.queue_rows(
            shop_id, limit=limit, offset=offset, state=state
        )
        items = rows[:limit]
        addresses = await point_addresses(
            self.session, {row["pickup_point_id"] for row in items}
        )
        lines = await order_lines(self.session, [row["order_id"] for row in items])
        data = [
            dict(
                row,
                pickup_point_address=addresses.get(row["pickup_point_id"]),
                items=lines[row["order_id"]],
            )
            for row in items
        ]
        next_offset = offset + limit if len(rows) > limit else None
        if state == "sent":
            return SentOrderPage(
                items=await self._sent_items(shop_id, data), next_offset=next_offset
            )
        page, item = _QUEUE_PAGES[state]
        return page(
            items=[item.model_validate(row) for row in data], next_offset=next_offset
        )

    async def _sent_items(
        self, shop_id: UUID, rows: list[dict[str, Any]]
    ) -> list[SentOrderItem]:
        """Each box with the point it went to: the locked route, else the buyer's agreement, else the buyer's own point."""
        order_ids = [row["order_id"] for row in rows]
        if not order_ids:
            return []
        routes: dict[UUID, dict[str, Any]] = {}
        for decision in await self.repository.agreed_options(order_ids):
            for item in (decision.option or {}).get("assignments", []):
                routes[UUID(item["parcel_id"])] = item
        for lock in await self.repository.active_route_locks(order_ids):
            for item in lock.assignments:
                routes[UUID(item["parcel_id"])] = item
        parcels: dict[UUID, list[Any]] = {order_id: [] for order_id in order_ids}
        for parcel in await self.repository.sent_parcels(order_ids):
            parcels[parcel.order_id].append(parcel)
        initial = await point_details(
            self.session, {row["pickup_point_id"] for row in rows}
        )
        numbers = await self.batches.repository.numbers(shop_id)
        dates = await self.repository.batch_dates(
            list({row["batch_id"] for row in rows})
        )
        items = []
        for row in rows:
            own = initial.get(row["pickup_point_id"])
            boxes = []
            # Without a route the box goes to the buyer's own point, unpriced.
            own_route = {
                "point_id": row["pickup_point_id"],
                "point_address": row["pickup_point_address"],
                "carrier_code": own and own.carrier_code,
                "price_kop": None,
                "days": None,
            }
            for parcel in parcels[row["order_id"]]:
                place = routes.get(parcel.id) or own_route
                boxes.append(
                    SentParcelItem(
                        id=parcel.id,
                        number=parcel.number,
                        weight_g=parcel.weight_g,
                        length_mm=parcel.length_mm,
                        width_mm=parcel.width_mm,
                        height_mm=parcel.height_mm,
                        handed_over_at=parcel.handed_over_at,
                        point_id=place["point_id"],
                        point_address=place.get("point_address"),
                        carrier_code=place["carrier_code"],
                        price_kop=place["price_kop"],
                        days=place.get("days"),
                    )
                )
            items.append(
                SentOrderItem(
                    **row,
                    batch_number=numbers[row["batch_id"]],
                    batch_created_at=dates[row["batch_id"]],
                    route_changed=any(
                        box.point_id != row["pickup_point_id"] for box in boxes
                    ),
                    parcels=boxes,
                )
            )
        return items

    async def read_contact(
        self, shop_id: UUID, order_id: UUID, protection: OrderDataProtection | None
    ) -> OrderContact:
        """The buyer's contact of an order in the shop, decrypted.

        Without ``protection`` or with unreadable data the contact is
        unavailable, which is not the same as the order having no contact.
        """
        ciphertext = await self.repository.contact(shop_id, order_id)
        if ciphertext is None:
            raise OrderContactNotFound
        if protection is None:
            raise OrderContactUnavailable
        try:
            return protection.decrypt_contact(ciphertext)
        except InvalidToken, ValidationError:
            raise OrderContactUnavailable from None

    async def create_delivery_draft(
        self, selection: DeliveryDraftCreate
    ) -> DeliveryDraftReceipt:
        """Reserve a pickup point choice for a limited time, before the order exists."""
        async with self.session.begin():
            if not await self.auth.is_enabled(selection.shop_id, lock=True):
                raise DraftSelectionUnavailable
            if not await is_active_point(
                self.session, selection.pickup_point_id, lock=True
            ):
                raise DraftSelectionUnavailable
            delivery_id = uuid4()
            expires_at = datetime.now(UTC) + DRAFT_LIFETIME
            self.repository.add(
                ShopOrder(
                    shop_id=selection.shop_id,
                    delivery_id=delivery_id,
                    initial_pickup_point_id=selection.pickup_point_id,
                    draft_expires_at=expires_at,
                )
            )
            return DeliveryDraftReceipt(delivery_id=delivery_id, expires_at=expires_at)

    async def start_preparation(
        self,
        shop_id: UUID,
        order_id: UUID,
        *,
        batch_id: UUID | None = None,
        batch_revision: int | None = None,
    ) -> PackingSnapshot:
        """Move an accepted order to packing, or reopen one that is already there.

        An order in a batch can be reopened only with the batch's current
        ``batch_id`` and ``batch_revision``; it is then taken out of the batch.
        """
        await self.auth.lock_shop_for_changes(shop_id)
        order = await self.repository.lock_work_order(shop_id, order_id)
        if order is None:
            raise WorkOrderNotFound
        if order.state not in ("accepted", "preparing"):
            raise OrderNotInPreparation
        if order.current_batch_id is not None:
            if batch_revision is None or order.current_batch_id != batch_id:
                raise BatchRevisionConflict
            await self.batches.detach_order(order, revision=batch_revision)

        order.state = "preparing"
        result = packing_snapshot(
            order, await self.repository.current_parcels(order.id)
        )
        await self.session.commit()
        return result

    async def get_packing(self, shop_id: UUID, order_id: UUID) -> PackingSnapshot:
        """The boxes of an order in packing, under a shared lock."""
        order = await self.repository.lock_work_order(shop_id, order_id, read=True)
        if order is None:
            raise WorkOrderNotFound
        if order.state != "preparing":
            raise OrderNotInPreparation
        return packing_snapshot(order, await self.repository.current_parcels(order.id))

    async def save_packing(
        self, shop_id: UUID, order_id: UUID, update: PackingUpdate
    ) -> PackingSnapshot:
        """Replace the boxes of an order in packing with the submitted set.

        ``update`` must carry the packing revision the client read. The revision
        grows only when some box is added or retired.
        """
        order = await self.repository.lock_work_order(shop_id, order_id)
        if order is None:
            raise WorkOrderNotFound
        if order.state != "preparing" or order.current_batch_id is not None:
            raise OrderNotInPreparation
        if order.packing_revision != update.packing_revision:
            raise PackingRevisionConflict

        current = await self.repository.current_parcels(order.id)
        changes = compare_packing(order.id, current, update)
        if changes.new or changes.retired:
            await self.repository.replace_parcels(changes.retired, changes.new)
            order.packing_revision += 1
        result = packing_snapshot(order, changes.result)
        await self.session.commit()
        return result

    async def record_handover(
        self,
        shop_id: UUID,
        order_id: UUID,
        account_id: UUID,
        update: HandoverUpdate,
    ) -> HandoverProgress:
        """Mark boxes of a batched order as handed over to the carrier.

        Boxes already handed over keep their first time and actor. Any new
        handover bumps the batch revision and may close the batch.
        """
        await self.auth.lock_shop_for_changes(shop_id)
        order = await self.repository.lock_work_order(shop_id, order_id)
        if order is None:
            raise WorkOrderNotFound
        if order.state != "preparing" or order.current_batch_id is None:
            raise OrderNotReadyForHandover

        batch = await get_batch(
            self.session, shop_id, order.current_batch_id, lock=True
        )
        parcels = {
            parcel.id: parcel
            for parcel in await self.repository.current_parcels(order.id)
        }
        if not update.parcel_ids <= parcels.keys():
            raise InvalidHandoverParcel

        changed = [
            parcels[parcel_id]
            for parcel_id in update.parcel_ids
            if parcels[parcel_id].handed_over_at is None
        ]
        if changed:
            confirmed_at = datetime.now(UTC)
            for parcel in changed:
                parcel.handed_over_at = confirmed_at
                parcel.handed_over_by_account_id = account_id
            batch.revision += 1
            await self.session.flush()
            await self.batches.close_if_shipped(batch)

        handed_over_count = sum(
            parcel.handed_over_at is not None for parcel in parcels.values()
        )
        result = HandoverProgress(
            order_id=order.id,
            handed_over_count=handed_over_count,
            parcel_count=len(parcels),
            is_complete=handed_over_count == len(parcels),
            batch_revision=batch.revision,
            batch_closed=not batch.is_open,
        )
        await self.session.commit()
        return result

    async def _absorb_selection(
        self, cancelled_order: ShopOrder, draft: ShopOrder
    ) -> None:
        """Give a cancelled order the delivery selection of a live draft, and drop the draft."""
        delivery_id = draft.delivery_id
        point_id = draft.initial_pickup_point_id
        expires_at = draft.draft_expires_at
        await self.repository.delete_draft(draft)
        cancelled_order.delivery_id = delivery_id
        cancelled_order.initial_pickup_point_id = point_id
        cancelled_order.draft_expires_at = expires_at

    async def submit_order(
        self,
        key_hash: str,
        submission: OrderSubmission,
        protection: OrderDataProtection | None,
    ) -> tuple[OrderReceipt, bool]:
        """Accept the shop's purchase; the flag tells whether it was accepted now.

        A repeated submission with the same content gets the original receipt.
        The same external number with other content is a conflict. An order
        the shop cancelled first stays cancelled, and takes over the selection
        if it had none, so that a late submission cannot revive it.
        """
        async with self.session.begin():
            shop_id = await self.auth.locked_shop_by_key(key_hash)
            order = await self.repository.lock_by_reference(
                shop_id, submission.external_order_id
            )
            if (
                order is not None
                and order.state == "cancelled"
                and order.submission_fingerprint is None
            ):
                if order.delivery_id is None:
                    draft = await self.repository.lock_live_draft(
                        shop_id, submission.delivery_id
                    )
                    if draft is not None:
                        await self._absorb_selection(order, draft)
                return _receipt(order), False

            if protection is None:
                raise OrderProtectionUnavailable
            fingerprint = protection.fingerprint(shop_id, submission)
            if order is not None:
                original = order.submission_fingerprint
                if original is None or not compare_digest(original, fingerprint):
                    raise OrderConflict
                return _receipt(order), False

            draft = await self.repository.lock_live_draft(
                shop_id, submission.delivery_id
            )
            if draft is None:
                raise DeliverySelectionUnavailable
            draft.state = "accepted"
            draft.external_order_id = submission.external_order_id
            draft.delivery_payer = submission.delivery_payer.value
            draft.allow_alternatives = submission.allow_alternatives
            draft.contact_ciphertext = protection.encrypt_contact(submission.contact)
            draft.submission_fingerprint = fingerprint
            self.repository.add_lines(draft.id, submission.items)
            return _receipt(draft), True

    async def cancel_order(self, key_hash: str, external_order_id: str) -> OrderReceipt:
        """Cancel the shop's purchase; an unknown external number is recorded as cancelled."""
        async with self.session.begin():
            shop_id = await self.auth.locked_shop_by_key(key_hash)
            order = await self.repository.lock_by_reference(shop_id, external_order_id)
            if order is None:
                order = ShopOrder(
                    shop_id=shop_id,
                    external_order_id=external_order_id,
                    state="cancelled",
                )
                self.repository.add(order)
                await self.session.flush()
            else:
                if order.current_batch_id is not None:
                    await self.batches.detach_order(order, cancelled=True)
                order.state = "cancelled"
            return _receipt(order)
