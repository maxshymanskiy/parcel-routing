from pydantic import BaseModel, StrictBool

from parcel_routing.partner_api.schemas import (
    ExternalOrderId,
    NonEmptyString,
    OrderContact,
)


class CheckoutOrder(BaseModel):
    external_order_id: ExternalOrderId
    delivery_id: NonEmptyString
    contact: OrderContact
    allow_alternatives: StrictBool = False
