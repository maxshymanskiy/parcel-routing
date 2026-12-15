"""The wire format of the carrier simulator.

These constants and models mirror ``protocol.py`` of the separate simulator package in
``demo/sandbox``; the two copies must stay identical, so change them together.
"""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt, SecretStr

type CarrierCode = Literal["novaposhta", "ukrposhta", "meest"]
type PointCode = Annotated[str, Field(min_length=1, max_length=200)]

NOVA_POSHTA_PATH = "/v2.0/json/"
UKRPOSHTA_PATH = "/ecom/0.0.1/shipments"
MEEST_PATH = "/v3.0/openAPI/parcel"
RECONCILIATION_PATH = "/sandbox/operations"
OPERATION_HEADER = "X-Sandbox-Operation-Id"


class WireModel(BaseModel):
    """Strict base of all wire models: unknown fields are errors, names work by alias or field."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class NovaPoshtaPlace(WireModel):
    weight_kg: PositiveFloat = Field(alias="weight")
    length_cm: PositiveFloat | None = Field(default=None, alias="volumetricLength")
    width_cm: PositiveFloat | None = Field(default=None, alias="volumetricWidth")
    height_cm: PositiveFloat | None = Field(default=None, alias="volumetricHeight")


class NovaPoshtaProperties(WireModel):
    sender: str = Field(alias="Sender")
    sender_address: PointCode = Field(alias="SenderAddress")
    recipient: str = Field(alias="Recipient")
    recipient_address: PointCode = Field(alias="RecipientAddress")
    payer: Literal["Sender", "Recipient"] = Field(alias="PayerType")
    payment_method: Literal["Cash", "NonCash"] = Field(alias="PaymentMethod")
    cargo: Literal["Parcel"] = Field(default="Parcel", alias="CargoType")
    service: Literal["WarehouseWarehouse", "WarehousePostomat"] = Field(
        alias="ServiceType"
    )
    weight_kg: PositiveFloat = Field(alias="Weight")
    seats: PositiveInt = Field(alias="SeatsAmount")
    places: Annotated[list[NovaPoshtaPlace], Field(min_length=1, alias="OptionsSeat")]


class NovaPoshtaRequest(WireModel):
    api_key: SecretStr = Field(alias="apiKey")
    model: Literal["InternetDocument"] = Field(alias="modelName")
    method: Literal["save"] = Field(alias="calledMethod")
    properties: NovaPoshtaProperties = Field(alias="methodProperties")


class UkrposhtaCounterparty(WireModel):
    uuid: UUID


class UkrposhtaPlace(WireModel):
    weight: PositiveInt
    length: PositiveInt | None = None
    width: PositiveInt | None = None
    height: PositiveInt | None = None


class UkrposhtaRequest(WireModel):
    sender: UkrposhtaCounterparty
    recipient: UkrposhtaCounterparty
    service: Literal["STANDARD", "EXPRESS"] = Field(alias="type")
    delivery_type: Literal["W2W"] = Field(default="W2W", alias="deliveryType")
    recipient_pays: bool = Field(alias="paidByRecipient")
    parcels: Annotated[list[UkrposhtaPlace], Field(min_length=1)]


class MeestCounterparty(WireModel):
    name: str
    phone: str
    branch_id: PointCode = Field(alias="branchID")
    service: Literal["Branch"] = "Branch"


class MeestPlace(WireModel):
    quantity: Literal[1] = 1
    weight_kg: PositiveFloat = Field(alias="placeWeight")
    volume_m3: PositiveFloat = Field(alias="placeVolume")
    length_cm: PositiveInt = Field(alias="length")
    width_cm: PositiveInt = Field(alias="width")
    height_cm: PositiveInt = Field(alias="height")


class MeestRequest(WireModel):
    contract_id: UUID = Field(alias="contractID")
    payer: bool = Field(alias="receiverPay")
    pay_type: Literal["cash", "noncash"] = Field(alias="payType")
    sender: MeestCounterparty
    receiver: MeestCounterparty
    places: Annotated[list[MeestPlace], Field(min_length=1, alias="placesItems")]
