"""Registering the shipments of locked orders with carriers, safely repeatable.

A registration row is created once per route group of an order and keeps its ID as the
simulator's operation ID. :meth:`ShipmentService.register` works in three phases: reserve rows
and commit, then for each claim talk to the simulator, then save each result in its own commit.
No database transaction stays open during an HTTP call.

A tracking number, once issued, is never replaced. A retry of a ``pending`` or ``unknown`` row
first asks the simulator whether it already has a result (reconciliation) and sends a new
registration only when it is sure there is none.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.modules.auth.service import AuthService
from parcel_routing.modules.catalog.service import point_details
from parcel_routing.modules.orders.batches.exceptions import BatchRevisionConflict
from parcel_routing.modules.orders.batches.service import get_batch
from parcel_routing.modules.planning.schemas import Assignment
from parcel_routing.modules.planning.tariffs import demo_tariffs

from . import repository
from .adapter import (
    CarrierSandbox,
    IssuedWaybill,
    MissingWaybill,
    RejectedWaybill,
    SandboxShipment,
    ShipmentParcel,
    UnknownWaybill,
    WaybillResult,
)
from .exceptions import ShipmentSelectionUnavailable
from .models import ShipmentRegistration
from .schemas import (
    LockedOrderItem,
    RegisterShipments,
    RegistrationDraft,
    RegistrationItem,
    RegistrationPage,
)

#: How long one attempt owns a registration; after that another request may take over.
ATTEMPT_LEASE = timedelta(minutes=2)


@dataclass(frozen=True)
class _Claim:
    """The right of one request to work on one registration during one attempt.

    ``reconcile_first`` is set for rows that may already exist at the carrier, and ``may_issue``
    says that the batch revision is current and all parcels are still pending.
    """

    registration_id: UUID
    attempt_id: UUID
    payload: SandboxShipment
    reconcile_first: bool
    may_issue: bool


def _shipment_groups(
    assignments: Iterable[dict], pending: set[UUID]
) -> dict[tuple[str, UUID, str], list[Assignment]]:
    groups: dict[tuple[str, UUID, str], list[Assignment]] = defaultdict(list)
    for value in assignments:
        assignment = Assignment.model_validate(value)
        if assignment.parcel_id in pending:
            groups[
                (assignment.carrier_code, assignment.point_id, assignment.service_code)
            ].append(assignment)
    return groups


async def _prepare_registration(
    session: AsyncSession,
    *,
    shop_id: UUID,
    batch_id: UUID,
    order_id: UUID,
    route_lock_id: UUID,
    customer_pays: bool,
    assignments: list[Assignment],
) -> ShipmentRegistration:
    """A new ``pending`` row for one route group, or a ``rejected`` one that is never sent.

    The row is rejected up front when the pickup point is gone, inactive or does not take the
    chosen service, or when the parcels do not make a valid simulator request.
    """
    first = assignments[0]
    registration = ShipmentRegistration(
        id=uuid4(),
        shop_id=shop_id,
        batch_id=batch_id,
        order_id=order_id,
        route_lock_id=route_lock_id,
        carrier_code=first.carrier_code,
        point_id=first.point_id,
        service_code=first.service_code,
        parcel_ids=[assignment.parcel_id for assignment in assignments],
        status="pending",
    )
    point = (await point_details(session, [first.point_id])).get(first.point_id)
    compatible_services = demo_tariffs().carriers.get(first.carrier_code, ())
    if (
        point is None
        or not point.active
        or point.carrier_code != first.carrier_code
        or not any(
            service.code == first.service_code
            and point.point_type in service.point_types
            for service in compatible_services
        )
    ):
        registration.status = "rejected"
        registration.error_code = "PICKUP_POINT_UNAVAILABLE"
        return registration

    try:
        payload = SandboxShipment(
            operation_id=registration.id,
            carrier_code=first.carrier_code,
            point_code=point.external_id,
            point_type=point.point_type,
            customer_pays=customer_pays,
            parcels=tuple(
                ShipmentParcel(
                    weight_g=assignment.weight_g,
                    length_mm=assignment.length_mm,
                    width_mm=assignment.width_mm,
                    height_mm=assignment.height_mm,
                )
                for assignment in assignments
            ),
        )
    except ValidationError:
        registration.status = "rejected"
        registration.error_code = "INVALID_SHIPMENT_DATA"
    else:
        registration.payload = payload.model_dump(mode="json")
    return registration


def _claim(
    row: ShipmentRegistration, now: datetime, *, is_new: bool, may_issue: bool
) -> _Claim | None:
    """Take the row for a new attempt, or return None when there is nothing to do.

    Issued rows, rows without payload and rows under an unexpired lease are left alone. A
    rejected row is retried only when ``may_issue`` is true. Taking the row sets a fresh
    ``attempt_id`` and lease and puts the status back to ``pending``; the attempt ID is how
    :meth:`ShipmentService._save_result` later knows that the row still belongs to this attempt.
    """
    if row.payload is None or row.status == "issued":
        return None
    if row.status == "rejected" and not may_issue:
        return None
    if row.lease_until is not None and row.lease_until > now:
        return None

    reconcile_first = not is_new and row.status in {"pending", "unknown"}
    row.attempt_id = uuid4()
    row.lease_until = now + ATTEMPT_LEASE
    row.status = "pending"
    row.error_code = None
    return _Claim(
        registration_id=row.id,
        attempt_id=row.attempt_id,
        payload=SandboxShipment.model_validate(row.payload),
        reconcile_first=reconcile_first,
        may_issue=may_issue,
    )


class ShipmentService:
    def __init__(
        self, session: AsyncSession, shop_id: UUID, sandbox: CarrierSandbox | None
    ) -> None:
        self.session = session
        self.shop_id = shop_id
        self.sandbox = sandbox
        self.auth = AuthService(session)

    async def read_page(self, batch_id: UUID) -> RegistrationPage:
        """The batch's locked orders, shipments still to register and registrations so far."""
        batch = await get_batch(self.session, self.shop_id, batch_id, read_lock=True)
        locked = await repository.locked_orders(self.session, self.shop_id, batch_id)
        total_orders = await repository.count_batch_orders(
            self.session, self.shop_id, batch_id
        )
        registrations = await repository.registrations_in_batch(
            self.session, self.shop_id, batch_id
        )
        order_numbers = await repository.order_numbers(
            self.session, self.shop_id, {row.order_id for row in registrations}
        )
        pending = await repository.pending_parcel_ids(
            self.session, [order.id for _, order in locked]
        )
        drafts = [
            RegistrationDraft(
                order_id=order.id,
                parcel_ids=[assignment.parcel_id for assignment in assignments],
                carrier_code=carrier,
                point_id=point_id,
                point_address=assignments[0].point_address,
                service_code=service,
            )
            for route_lock, order in locked
            for (carrier, point_id, service), assignments in _shipment_groups(
                route_lock.assignments, pending
            ).items()
        ]
        return RegistrationPage(
            revision=batch.revision,
            locked_orders=len(locked),
            total_orders=total_orders,
            orders=[
                LockedOrderItem(
                    order_id=order.id, external_order_id=order.external_order_id
                )
                for _, order in locked
            ],
            drafts=drafts,
            registrations=[
                RegistrationItem.model_validate(registration).model_copy(
                    update={
                        "order_external_id": order_numbers.get(registration.order_id)
                    }
                )
                for registration in registrations
            ],
        )

    async def _reserve(
        self, batch_id: UUID, request: RegisterShipments
    ) -> list[_Claim]:
        """Phase one: lock rows, create missing registrations, claim the ones to work on.

        New rows are created only when ``request.revision`` is the batch's current revision;
        for a stale revision existing rows may still be retried to finish earlier work, but
        they get no right to issue (``may_issue``), and a missing row is a revision conflict.
        If any selected order has no route group at all, nothing is saved.
        """
        await self.auth.lock_shop_for_changes(self.shop_id)
        batch = await get_batch(self.session, self.shop_id, batch_id, lock=True)
        current = batch.revision == request.revision
        selected = set(request.order_ids)
        registrations = [
            row
            for row in await repository.registrations_in_batch(
                self.session, self.shop_id, batch_id, lock=True
            )
            if row.order_id in selected
        ]
        by_group = {
            (row.route_lock_id, row.carrier_code, row.point_id, row.service_code): row
            for row in registrations
        }
        seen_orders = {row.order_id for row in registrations}
        may_issue: set[UUID] = set()
        new_ids: set[UUID] = set()
        pending = await repository.pending_parcel_ids(self.session, selected)
        for route_lock, order in await repository.locked_orders(
            self.session, self.shop_id, batch_id
        ):
            if order.id not in selected:
                continue
            groups = _shipment_groups(route_lock.assignments, pending)
            for key, assignments in groups.items():
                seen_orders.add(order.id)
                row = by_group.get((route_lock.id, *key))
                if row is None:
                    if not current:
                        raise BatchRevisionConflict

                    row = await _prepare_registration(
                        self.session,
                        shop_id=self.shop_id,
                        batch_id=batch_id,
                        order_id=order.id,
                        route_lock_id=route_lock.id,
                        customer_pays=order.delivery_payer == "CUSTOMER",
                        assignments=assignments,
                    )
                    self.session.add(row)
                    registrations.append(row)
                    new_ids.add(row.id)
                if current and set(row.parcel_ids) <= pending:
                    may_issue.add(row.id)

        if seen_orders != selected:
            raise ShipmentSelectionUnavailable
        now = datetime.now(UTC)
        claims = [
            claim
            for row in registrations
            if (
                claim := _claim(
                    row, now, is_new=row.id in new_ids, may_issue=row.id in may_issue
                )
            )
            is not None
        ]
        await self.session.commit()
        return claims

    async def _may_send(self, claim: _Claim) -> bool:
        """Last check before a registration request: the row is still ours and still eligible.

        The order may have been changed while earlier claims were being sent. On success the
        lease is extended, because the HTTP call is about to start.
        """
        if not claim.may_issue:
            return False
        await self.auth.lock_shop_for_changes(self.shop_id)
        row = await repository.get_registration_for_update(
            self.session, claim.registration_id
        )
        eligible = (
            row.attempt_id == claim.attempt_id
            and await repository.registration_eligibility(self.session, row)
        )
        if eligible:
            row.lease_until = datetime.now(UTC) + ATTEMPT_LEASE
        await self.session.commit()
        return eligible

    async def _send(self, claim: _Claim) -> WaybillResult:
        """Phase two: reconcile if needed, then register, and return the outcome.

        A row that may already exist at the carrier (``reconcile_first``) is looked up first. A
        known result is final: a number is kept, and a rejection becomes "unknown" because a
        lookup cannot prove that the operation is refused. Only when the simulator reports the
        operation as missing do we go on to register, and only if :meth:`_may_send` agrees. If it
        does not, a row that may exist stays "unknown" and a new one is rejected. A conflict on
        the operation ID means the simulator saw this ID with different content, so it is
        "unknown", never a fresh rejection. Without a configured simulator nothing is sent.
        """
        if self.sandbox is None:
            if claim.reconcile_first:
                return UnknownWaybill("SANDBOX_NOT_CONFIGURED")
            return RejectedWaybill("SANDBOX_NOT_CONFIGURED")

        if claim.reconcile_first:
            known = await self.sandbox.reconcile(
                claim.payload.carrier_code, claim.payload.operation_id
            )
            if isinstance(known, RejectedWaybill):
                return UnknownWaybill(known.code)
            if not isinstance(known, MissingWaybill):
                return known

        if not await self._may_send(claim):
            if claim.reconcile_first:
                return UnknownWaybill("OPERATION_NOT_FOUND")
            return RejectedWaybill("ORDER_NO_LONGER_ELIGIBLE")
        result = await self.sandbox.register(claim.payload)
        if (
            isinstance(result, RejectedWaybill)
            and result.code == "OPERATION_ID_CONFLICT"
        ):
            return UnknownWaybill(result.code)
        return result

    async def _save_result(self, claim: _Claim, result: WaybillResult) -> None:
        """Phase three: write the outcome, only if the row is still held by this attempt.

        If another request took the row over after the lease expired, the result is dropped
        and the row stays as that request left it.
        """
        row = await repository.get_registration_for_update(
            self.session, claim.registration_id
        )
        if row.attempt_id == claim.attempt_id:
            row.attempt_id = None
            row.lease_until = None
            match result:
                case IssuedWaybill(number):
                    row.status = "issued"
                    row.tracking_number = number
                    row.error_code = None
                case RejectedWaybill(code):
                    row.status = "rejected"
                    row.error_code = code
                case UnknownWaybill(code):
                    row.status = "unknown"
                    row.error_code = code
        await self.session.commit()

    async def register(
        self, batch_id: UUID, request: RegisterShipments
    ) -> RegistrationPage:
        """Register the selected orders and return the page as it is afterwards.

        Claims are processed one after another, each saved in its own commit, so a failure
        later in the list does not lose the tracking numbers already issued. A reservation
        error rolls back and is raised unchanged.
        """
        try:
            claims = await self._reserve(batch_id, request)
        except Exception:
            await self.session.rollback()
            raise

        for claim in claims:
            result = await self._send(claim)
            await self._save_result(claim, result)
        return await self.read_page(batch_id)
