from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from parcel_routing.partner_api.schemas import DeliveryPayer

type WorkQueue = Literal["accepted", "preparing"]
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
