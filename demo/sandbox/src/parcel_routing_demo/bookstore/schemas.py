from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints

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


class CartLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    book_id: NonEmptyString
    quantity: Annotated[int, Field(strict=True, ge=1, le=99)]


class CheckoutOrder(BaseModel):
    external_order_id: ExternalOrderId
    delivery_id: NonEmptyString
    contact: OrderContact
    cart: Annotated[list[CartLine], Field(min_length=1, max_length=20)]
    allow_alternatives: StrictBool = False


class OrderCancellation(BaseModel):
    external_order_id: ExternalOrderId
