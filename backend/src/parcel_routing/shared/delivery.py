"""Who pays for delivery: the store or the buyer."""

from enum import StrEnum


class DeliveryPayer(StrEnum):
    STORE = "STORE"
    CUSTOMER = "CUSTOMER"
