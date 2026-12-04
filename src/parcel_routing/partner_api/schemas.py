from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, StrictBool, StringConstraints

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


class DeliveryPayer(StrEnum):
    STORE = "STORE"
    CUSTOMER = "CUSTOMER"


class OrderContact(BaseModel):
    name: NonEmptyString
    phone: NonEmptyString


class OrderSubmission(BaseModel):
    external_order_id: ExternalOrderId
    delivery_payer: DeliveryPayer
    delivery_id: NonEmptyString
    contact: OrderContact
    allow_alternatives: StrictBool = False


class OrderCancellation(BaseModel):
    external_order_id: ExternalOrderId


class OrderStatus(StrEnum):
    ACCEPTED = "ACCEPTED"
    CANCELLED = "CANCELLED"


class OrderReceipt(BaseModel):
    order_id: NonEmptyString
    status: OrderStatus
