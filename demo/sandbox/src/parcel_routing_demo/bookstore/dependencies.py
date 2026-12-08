from collections.abc import AsyncIterator
from typing import Annotated

import httpx
from fastapi import Depends

from .config import settings


async def get_partner_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        base_url=str(
            settings.parcel_routing_api_origin or settings.parcel_routing_origin
        ),
        headers={"Authorization": f"Bearer {settings.shop_key.get_secret_value()}"},
        timeout=5.0,
        trust_env=False,
    ) as client:
        yield client


PartnerClientDep = Annotated[httpx.AsyncClient, Depends(get_partner_client)]
