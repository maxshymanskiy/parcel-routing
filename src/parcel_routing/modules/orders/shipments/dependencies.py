from collections.abc import AsyncIterator
from typing import Annotated

import httpx
from fastapi import Depends

from parcel_routing.dependencies import SessionDep
from parcel_routing.modules.auth.dependencies import CabinetShopDep

from .adapter import CarrierSandbox
from .config import registration_settings
from .service import ShipmentService


async def get_shipment_service(
    shop_id: CabinetShopDep, session: SessionDep
) -> AsyncIterator[ShipmentService]:
    key = registration_settings.shop_keys.get(shop_id)
    if registration_settings.url is None or key is None:
        yield ShipmentService(session, shop_id, None)
        return

    async with httpx.AsyncClient(
        base_url=str(registration_settings.url), timeout=4, trust_env=False
    ) as client:
        yield ShipmentService(
            session,
            shop_id,
            CarrierSandbox(client, key, registration_settings.ukrposhta_bearer),
        )


ShipmentServiceDep = Annotated[ShipmentService, Depends(get_shipment_service)]
