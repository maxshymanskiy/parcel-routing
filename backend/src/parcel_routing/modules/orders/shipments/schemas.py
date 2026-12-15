"""Request and response bodies of the shipment registration routes."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

type RegistrationStatus = Literal["pending", "unknown", "rejected", "issued"]


class RegisterShipments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: Annotated[int, Field(strict=True, ge=0, le=2**31 - 1)]
    order_ids: Annotated[list[UUID], Field(min_length=1)]

    @model_validator(mode="after")
    def require_distinct_orders(self) -> RegisterShipments:
        if len(set(self.order_ids)) != len(self.order_ids):
            raise ValueError("Select each order once.")
        return self


class LockedOrderItem(BaseModel):
    order_id: UUID
    external_order_id: str


class RegistrationItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_id: UUID
    order_external_id: str | None = None
    parcel_ids: list[UUID]
    carrier_code: str
    point_id: UUID
    status: RegistrationStatus
    tracking_number: str | None
    error_code: str | None


class RegistrationDraft(BaseModel):
    order_id: UUID
    parcel_ids: list[UUID]
    carrier_code: str
    point_id: UUID
    point_address: str | None
    service_code: str


class RegistrationPage(BaseModel):
    revision: int
    locked_orders: int
    total_orders: int
    orders: list[LockedOrderItem]
    drafts: list[RegistrationDraft]
    registrations: list[RegistrationItem]
