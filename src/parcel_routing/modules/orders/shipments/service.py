from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.modules.catalog.service import point_details
from parcel_routing.modules.orders.batches.exceptions import BatchRevisionConflict
from parcel_routing.modules.orders.batches.service import (
    get_batch,
    lock_shop_for_batch_change,
)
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

ATTEMPT_LEASE = timedelta(minutes=2)


@dataclass(frozen=True)
class _Claim:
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

    async def read_page(self, batch_id: UUID) -> RegistrationPage:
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
        await lock_shop_for_batch_change(self.session, self.shop_id)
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
        if not claim.may_issue:
            return False
        await lock_shop_for_batch_change(self.session, self.shop_id)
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
        try:
            claims = await self._reserve(batch_id, request)
        except Exception:
            await self.session.rollback()
            raise

        for claim in claims:
            result = await self._send(claim)
            await self._save_result(claim, result)
        return await self.read_page(batch_id)
