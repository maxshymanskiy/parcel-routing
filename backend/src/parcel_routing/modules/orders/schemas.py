"""Request and response shapes of the order flow.

The partner API shapes (submission, cancellation, receipts) and the cabinet
shapes (work queues, packing, handover) live together because they describe
the same purchase at different stages.
"""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

from parcel_routing.shared.delivery import DeliveryPayer

type WorkQueue = Literal["accepted", "preparing", "batched", "sent"]
type Measurement = Annotated[int, Field(strict=True, gt=0, le=2**31 - 1)]


type ItemName = Annotated[
    str,
    StringConstraints(
        min_length=1, max_length=255, strip_whitespace=True, pattern=r"^[^\x00]+$"
    ),
]


class OrderLine(BaseModel):
    """One purchased product the manager has to pack."""

    model_config = ConfigDict(extra="forbid")

    name: ItemName
    quantity: Annotated[int, Field(strict=True, ge=1, le=10_000)]
    unit_price_kop: Annotated[int, Field(strict=True, ge=0, le=2**31 - 1)]


class NewOrderItem(BaseModel):
    order_id: UUID
    external_order_id: str
    pickup_point_id: UUID
    pickup_point_address: str | None
    delivery_payer: DeliveryPayer
    allow_alternatives: bool
    items: list[OrderLine] = Field(default_factory=list)


class NewOrderPage(BaseModel):
    items: list[NewOrderItem]
    next_offset: int | None


class PreparingOrderItem(NewOrderItem):
    parcel_count: int
    ready_for_batch: bool


class PreparingOrderPage(BaseModel):
    items: list[PreparingOrderItem]
    next_offset: int | None


class ParcelMeasurements(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weight_g: Measurement | None = None
    length_mm: Measurement | None = None
    width_mm: Measurement | None = None
    height_mm: Measurement | None = None


class ParcelUpdate(ParcelMeasurements):
    id: UUID | None = None


class ParcelItem(ParcelMeasurements):
    id: UUID
    number: int


class PackingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    packing_revision: Annotated[int, Field(strict=True, ge=0, le=2**31 - 1)]
    parcels: list[ParcelUpdate]


class PackingSnapshot(BaseModel):
    order_id: UUID
    packing_revision: int
    parcels: list[ParcelItem]


class PreparationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: UUID
    batch_revision: Annotated[int, Field(strict=True, ge=0, le=2**31 - 1)]


class TransferOrderItem(NewOrderItem):
    batch_id: UUID
    handed_over_count: int
    parcel_count: int


class TransferOrderPage(BaseModel):
    items: list[TransferOrderItem]
    next_offset: int | None


class SentParcelItem(ParcelItem):
    """A box the carrier took and the point it was sent to."""

    handed_over_at: datetime
    point_id: UUID
    point_address: str | None
    carrier_code: str | None
    price_kop: int | None
    days: int | None


class SentOrderItem(TransferOrderItem):
    batch_number: int
    batch_created_at: datetime
    route_changed: bool
    parcels: list[SentParcelItem]


class SentOrderPage(BaseModel):
    items: list[SentOrderItem]
    next_offset: int | None


class HandoverUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_ids: Annotated[set[UUID], Field(min_length=1)]


class HandoverProgress(BaseModel):
    order_id: UUID
    handed_over_count: int
    parcel_count: int
    is_complete: bool
    batch_revision: int
    batch_closed: bool


type NonEmptyString = Annotated[
    str, StringConstraints(min_length=1, strip_whitespace=True)
]
type ExternalOrderId = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=255, pattern=r"^[^\x00]+$"),
]


class DeliverySelectionMessage(BaseModel):
    type: Literal["delivery.selected"]
    delivery_id: NonEmptyString


class OrderContact(BaseModel):
    name: NonEmptyString
    phone: NonEmptyString


class OrderSubmission(BaseModel):
    external_order_id: ExternalOrderId
    delivery_payer: DeliveryPayer
    delivery_id: NonEmptyString
    contact: OrderContact
    items: Annotated[list[OrderLine], Field(min_length=1, max_length=100)]
    allow_alternatives: StrictBool = False


class OrderCancellation(BaseModel):
    external_order_id: ExternalOrderId


class OrderStatus(StrEnum):
    ACCEPTED = "ACCEPTED"
    CANCELLED = "CANCELLED"


class OrderReceipt(BaseModel):
    order_id: NonEmptyString
    status: OrderStatus


class DeliveryDraftCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shop_id: UUID
    pickup_point_id: UUID


class DeliveryDraftReceipt(BaseModel):
    delivery_id: UUID
    expires_at: datetime
