from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from parcel_routing.partner_api.schemas import DeliveryPayer

type WorkQueue = Literal["accepted", "preparing", "batched", "sent"]
type Measurement = Annotated[int, Field(strict=True, gt=0, le=2**31 - 1)]


class NewOrderItem(BaseModel):
    order_id: UUID
    external_order_id: str
    pickup_point_id: UUID
    pickup_point_address: str | None
    delivery_payer: DeliveryPayer
    allow_alternatives: bool


class NewOrderPage(BaseModel):
    items: list[NewOrderItem]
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


class HandoverUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parcel_ids: Annotated[set[UUID], Field(min_length=1)]


class HandoverProgress(BaseModel):
    order_id: UUID
    handed_over_count: int
    parcel_count: int
    is_complete: bool
    batch_revision: int
