"""Cabinet route that shows the buyer's contact of an order."""

from uuid import UUID

from fastapi import APIRouter, Response

from parcel_routing.modules.auth.dependencies import CabinetShopDep

from .dependencies import OrderProtectionDep, OrderServiceDep
from .schemas import OrderContact

router = APIRouter(prefix="/api/v1/cabinet", tags=["cabinet"])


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
