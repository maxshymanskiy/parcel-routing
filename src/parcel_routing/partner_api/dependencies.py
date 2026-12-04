from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from parcel_routing.config import settings

from .crud import UnknownShopKey
from .protection import OrderDataProtection, hash_shop_key

bearer = HTTPBearer(auto_error=False)
order_protection = (
    OrderDataProtection(settings.order_secret_key.get_secret_value())
    if settings.order_secret_key is not None
    else None
)


def get_shop_key_hash(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    if credentials is None:
        raise UnknownShopKey
    return hash_shop_key(credentials.credentials)


def get_order_protection() -> OrderDataProtection | None:
    return order_protection


ShopKeyHashDep = Annotated[str, Depends(get_shop_key_hash)]
OrderProtectionDep = Annotated[
    OrderDataProtection | None, Depends(get_order_protection)
]
