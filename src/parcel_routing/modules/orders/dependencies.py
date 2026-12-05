from typing import Annotated

from fastapi import Depends

from parcel_routing.core.config import settings
from parcel_routing.dependencies import SessionDep

from .protection import OrderDataProtection
from .service import OrderService

order_protection = (
    OrderDataProtection(settings.order_secret_key.get_secret_value())
    if settings.order_secret_key is not None
    else None
)


def get_order_protection() -> OrderDataProtection | None:
    return order_protection


def get_order_service(session: SessionDep) -> OrderService:
    return OrderService(session)


OrderProtectionDep = Annotated[
    OrderDataProtection | None, Depends(get_order_protection)
]
OrderServiceDep = Annotated[OrderService, Depends(get_order_service)]
