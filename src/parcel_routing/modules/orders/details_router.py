from uuid import UUID

from fastapi import APIRouter, Request, Response

from parcel_routing.core.config import settings
from parcel_routing.modules.auth.dependencies import CabinetShopDep

from .dependencies import OrderProtectionDep, OrderServiceDep
from .schemas import IntegrationInfo, OrderContact

router = APIRouter(prefix="/api/v1/cabinet", tags=["cabinet"])


@router.get("/integration")
async def get_integration(request: Request, shop_id: CabinetShopDep) -> IntegrationInfo:
    origin = settings.widget_origins.get(shop_id)
    return IntegrationInfo(
        shop_id=shop_id,
        allowed_origin=str(origin) if origin else None,
        widget_url=str(
            request.url_for("widget").include_query_params(
                shop_id=shop_id, city_katottg="UA56060470010041018"
            )
        ),
    )


@router.get("/orders/{order_id}/contact")
async def get_order_contact(
    order_id: UUID,
    response: Response,
    shop_id: CabinetShopDep,
    service: OrderServiceDep,
    protection: OrderProtectionDep,
) -> OrderContact:
    contact = await service.read_contact(shop_id, order_id, protection)
    response.headers["Cache-Control"] = "no-store"
    return contact
