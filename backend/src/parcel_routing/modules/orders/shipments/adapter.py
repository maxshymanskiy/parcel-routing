"""Talking to the carrier simulator: registering a shipment and asking what happened.

The simulator speaks three carrier-shaped dialects with synthetic parties and keys. This module
builds each request body from a :class:`SandboxShipment` and sorts every reply into one of four
outcomes (issued, rejected, unknown, missing), so the service never sees HTTP details. A network
failure or an unexpected reply is "unknown", never "rejected": the simulator may have recorded
the operation anyway, and only reconciliation can tell.
"""

from dataclasses import dataclass
from math import ceil, prod
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, SecretStr

from .sandbox_protocol import (
    MEEST_PATH,
    NOVA_POSHTA_PATH,
    OPERATION_HEADER,
    RECONCILIATION_PATH,
    UKRPOSHTA_PATH,
    CarrierCode,
    MeestCounterparty,
    MeestPlace,
    MeestRequest,
    NovaPoshtaPlace,
    NovaPoshtaProperties,
    PointCode,
    UkrposhtaCounterparty,
    UkrposhtaPlace,
    UkrposhtaRequest,
)

TEST_SENDER = UUID("65b5520b-09a7-4d33-83b0-29febfd93875")
TEST_RECIPIENT = UUID("4be43779-f053-49b7-8d95-93b2da8531d6")
TEST_CONTRACT = UUID("5a8773f3-c9e4-4fbd-b81c-5aa579e10ca9")
TEST_ORIGIN = "sandbox-sender-branch"


class ShipmentParcel(BaseModel):
    model_config = ConfigDict(frozen=True)

    weight_g: PositiveInt
    length_mm: PositiveInt | None = None
    width_mm: PositiveInt | None = None
    height_mm: PositiveInt | None = None


class SandboxShipment(BaseModel):
    """One registration request, stored as JSON in the registration row.

    ``operation_id`` is the registration ID, so every retry of the same registration is the same
    operation for the simulator.
    """

    model_config = ConfigDict(frozen=True)

    operation_id: UUID
    carrier_code: CarrierCode
    point_code: PointCode
    point_type: Literal["branch", "locker"]
    customer_pays: bool
    parcels: Annotated[tuple[ShipmentParcel, ...], Field(min_length=1)]


@dataclass(frozen=True)
class IssuedWaybill:
    """The carrier issued this tracking number."""

    tracking_number: str


@dataclass(frozen=True)
class RejectedWaybill:
    """The carrier (or our own check) definitely refused the shipment."""

    code: str


@dataclass(frozen=True)
class UnknownWaybill:
    """The outcome is not known; the operation may or may not exist at the carrier."""

    code: str


@dataclass(frozen=True)
class MissingWaybill:
    """The simulator has no committed result for this operation."""


type WaybillResult = IssuedWaybill | RejectedWaybill | UnknownWaybill
type ReconcileResult = WaybillResult | MissingWaybill


def _nova_poshta_payload(shipment: SandboxShipment, key: str) -> dict:
    places = [
        NovaPoshtaPlace(
            weight_kg=parcel.weight_g / 1000,
            length_cm=parcel.length_mm / 10 if parcel.length_mm is not None else None,
            width_cm=parcel.width_mm / 10 if parcel.width_mm is not None else None,
            height_cm=parcel.height_mm / 10 if parcel.height_mm is not None else None,
        )
        for parcel in shipment.parcels
    ]
    properties = NovaPoshtaProperties(
        sender=str(TEST_SENDER),
        sender_address=TEST_ORIGIN,
        recipient=str(TEST_RECIPIENT),
        recipient_address=shipment.point_code,
        payer="Recipient" if shipment.customer_pays else "Sender",
        payment_method="Cash" if shipment.customer_pays else "NonCash",
        service=(
            "WarehousePostomat"
            if shipment.point_type == "locker"
            else "WarehouseWarehouse"
        ),
        weight_kg=sum(parcel.weight_g for parcel in shipment.parcels) / 1000,
        seats=len(places),
        places=places,
    )
    return {
        "apiKey": key,
        "modelName": "InternetDocument",
        "calledMethod": "save",
        "methodProperties": properties.model_dump(by_alias=True, exclude_none=True),
    }


def _round_centimeters(mm: int | None) -> int | None:
    return ceil(mm / 10) if mm is not None else None


def _ukrposhta_payload(shipment: SandboxShipment) -> dict:
    places = [
        UkrposhtaPlace(
            weight=parcel.weight_g,
            length=_round_centimeters(parcel.length_mm),
            width=_round_centimeters(parcel.width_mm),
            height=_round_centimeters(parcel.height_mm),
        )
        for parcel in shipment.parcels
    ]
    # A local recipient record for each destination models an already saved client.
    recipient_id = uuid5(
        NAMESPACE_URL, f"parcel-routing-sandbox:ukrposhta:{shipment.point_code}"
    )
    request = UkrposhtaRequest(
        sender=UkrposhtaCounterparty(uuid=TEST_SENDER),
        recipient=UkrposhtaCounterparty(uuid=recipient_id),
        service="STANDARD",
        recipient_pays=shipment.customer_pays,
        parcels=places,
    )
    return request.model_dump(mode="json", by_alias=True, exclude_none=True)


def _meest_payload(shipment: SandboxShipment) -> dict | None:
    places: list[MeestPlace] = []
    for parcel in shipment.parcels:
        length = parcel.length_mm
        width = parcel.width_mm
        height = parcel.height_mm
        if length is None or width is None or height is None:
            return None
        places.append(
            MeestPlace(
                weight_kg=parcel.weight_g / 1000,
                volume_m3=prod((length, width, height)) / 1_000_000_000,
                length_cm=ceil(length / 10),
                width_cm=ceil(width / 10),
                height_cm=ceil(height / 10),
            )
        )

    request = MeestRequest(
        contract_id=TEST_CONTRACT,
        payer=shipment.customer_pays,
        pay_type="cash" if shipment.customer_pays else "noncash",
        sender=MeestCounterparty(
            name="Sandbox Sender", phone="+380000000001", branch_id=TEST_ORIGIN
        ),
        receiver=MeestCounterparty(
            name="Sandbox Recipient",
            phone="+380000000002",
            branch_id=shipment.point_code,
        ),
        places=places,
    )
    return request.model_dump(mode="json", by_alias=True)


def _failure(response: httpx.Response) -> RejectedWaybill | UnknownWaybill:
    match response.status_code:
        case 401 | 403:
            return RejectedWaybill("INVALID_TEST_CREDENTIALS")
        case 400 | 422:
            return RejectedWaybill("INVALID_FIELDS")
        case 409:
            return RejectedWaybill("OPERATION_ID_CONFLICT")
        case _:
            return UnknownWaybill("SANDBOX_UNAVAILABLE")


def _number(value: object) -> WaybillResult:
    if isinstance(value, str) and value.startswith("TEST-") and len(value) <= 100:
        return IssuedWaybill(value)
    return UnknownWaybill("INVALID_SANDBOX_RESPONSE")


def _registration_result(
    response: httpx.Response, carrier: CarrierCode
) -> WaybillResult:
    if not response.is_success:
        return _failure(response)
    try:
        data = response.json()
        match carrier:
            case "novaposhta":
                if data["success"] is False:
                    return RejectedWaybill("INVALID_FIELDS")
                return _number(data["data"][0]["IntDocNumber"])
            case "ukrposhta":
                return _number(data["barcode"])
            case "meest":
                if data["status"].lower() == "error":
                    return RejectedWaybill("INVALID_FIELDS")
                return _number(data["result"]["barCode"])
    except ValueError, TypeError, KeyError, IndexError, AttributeError:
        return UnknownWaybill("INVALID_SANDBOX_RESPONSE")


class CarrierSandbox:
    """Calls carrier-shaped endpoints using only synthetic parties and keys.

    Neither method raises on network or protocol problems; they return an "unknown" result.
    """

    def __init__(
        self, client: httpx.AsyncClient, key: SecretStr, ukrposhta_bearer: SecretStr
    ) -> None:
        self.client = client
        self.key = key
        self.ukrposhta_bearer = ukrposhta_bearer

    async def register(self, shipment: SandboxShipment) -> WaybillResult:
        """Send the shipment to its carrier's endpoint with the operation ID in a header.

        Meest needs all dimensions; without them the shipment is rejected before any request.
        """
        headers = {OPERATION_HEADER: str(shipment.operation_id)}
        key = self.key.get_secret_value()
        try:
            match shipment.carrier_code:
                case "novaposhta":
                    response = await self.client.post(
                        NOVA_POSHTA_PATH,
                        headers=headers,
                        json=_nova_poshta_payload(shipment, key),
                    )
                case "ukrposhta":
                    headers["Authorization"] = (
                        f"Bearer {self.ukrposhta_bearer.get_secret_value()}"
                    )
                    response = await self.client.post(
                        UKRPOSHTA_PATH,
                        headers=headers,
                        params={"token": key},
                        json=_ukrposhta_payload(shipment),
                    )
                case "meest":
                    payload = _meest_payload(shipment)
                    if payload is None:
                        return RejectedWaybill("MEEST_DIMENSIONS_REQUIRED")
                    headers["token"] = key
                    response = await self.client.post(
                        MEEST_PATH, headers=headers, json=payload
                    )
        except httpx.RequestError:
            return UnknownWaybill("SANDBOX_UNAVAILABLE")
        return _registration_result(response, shipment.carrier_code)

    async def reconcile(
        self, carrier: CarrierCode, operation_id: UUID
    ) -> ReconcileResult:
        """Ask the simulator what it committed for ``operation_id``.

        Only a 404 with the detail ``OPERATION_NOT_FOUND`` means "missing": the simulator has
        nothing, so sending again cannot duplicate. Any other 404 is an unknown result.
        """
        try:
            response = await self.client.get(
                f"{RECONCILIATION_PATH}/{carrier}/{operation_id}",
                headers={"Authorization": f"Bearer {self.key.get_secret_value()}"},
            )
        except httpx.RequestError:
            return UnknownWaybill("SANDBOX_UNAVAILABLE")
        if response.status_code == 404:
            try:
                payload = response.json()
            except ValueError:
                payload = None
            if (
                isinstance(payload, dict)
                and payload.get("detail") == "OPERATION_NOT_FOUND"
            ):
                return MissingWaybill()
            return UnknownWaybill("INVALID_SANDBOX_RESPONSE")
        if not response.is_success:
            return _failure(response)
        try:
            return _number(response.json()["tracking_number"])
        except ValueError, TypeError, KeyError:
            return UnknownWaybill("INVALID_SANDBOX_RESPONSE")
