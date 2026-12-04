from uuid import UUID

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, ValidationError
from sqlalchemy import select

from parcel_routing.config import settings
from parcel_routing.dependencies import SessionDep
from parcel_routing.models import ShopOrder
from parcel_routing.partner_api.dependencies import OrderProtectionDep
from parcel_routing.partner_api.schemas import OrderContact

from .dependencies import CabinetShopDep

router = APIRouter(prefix="/api/v1/cabinet", tags=["cabinet"])


class IntegrationInfo(BaseModel):
    shop_id: UUID
    allowed_origin: str | None
    widget_url: str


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
    session: SessionDep,
    protection: OrderProtectionDep,
) -> OrderContact:
    ciphertext = await session.scalar(
        select(ShopOrder.contact_ciphertext).where(
            ShopOrder.id == order_id,
            ShopOrder.shop_id == shop_id,
            ShopOrder.contact_ciphertext.is_not(None),
        )
    )
    if ciphertext is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "ORDER_CONTACT_NOT_FOUND")
    if protection is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "ORDER_CONTACT_UNAVAILABLE"
        )
    try:
        contact = protection.decrypt_contact(ciphertext)
        response.headers["Cache-Control"] = "no-store"
        return contact
    except InvalidToken, ValidationError:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "ORDER_CONTACT_UNAVAILABLE"
        ) from None
