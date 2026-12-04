from uuid import UUID

from pydantic import BaseModel

from parcel_routing.partner_api.schemas import DeliveryPayer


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
