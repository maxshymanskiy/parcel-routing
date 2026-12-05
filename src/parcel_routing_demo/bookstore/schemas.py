from typing import Annotated

from pydantic import BaseModel, StrictBool, StringConstraints

type NonEmptyString = Annotated[
    str, StringConstraints(min_length=1, strip_whitespace=True)
]
type ExternalOrderId = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=255, pattern=r"^[^\x00]+$"),
]


class OrderContact(BaseModel):
    name: NonEmptyString
    phone: NonEmptyString


class CheckoutOrder(BaseModel):
    external_order_id: ExternalOrderId
    delivery_id: NonEmptyString
    contact: OrderContact
    allow_alternatives: StrictBool = False


class OrderCancellation(BaseModel):
    external_order_id: ExternalOrderId
