"""Cabinet login and the integration page: widget link and shop key."""

from fastapi import APIRouter, Request, Response

from parcel_routing.core.config import settings

from .dependencies import (
    AuthServiceDep,
    CabinetShopDep,
    StaffDep,
    cabinet_backend,
    fastapi_users,
)
from .exceptions import CabinetAccessUnavailable
from .schemas import IntegrationInfo, KeyReceipt, KeyRequest

router = APIRouter(prefix="/api/v1/cabinet", tags=["cabinet"])
router.include_router(fastapi_users.get_auth_router(cabinet_backend), prefix="/auth")


@router.get("/integration")
async def get_integration(
    request: Request, account: StaffDep, shop_id: CabinetShopDep, auth: AuthServiceDep
) -> IntegrationInfo:
    shop = await auth.enabled_shop(shop_id)
    if shop is None:
        raise CabinetAccessUnavailable
    return IntegrationInfo(
        shop_id=shop_id,
        allowed_origin=auth.widget_origin(shop, settings.widget_origins),
        widget_url=str(
            request.url_for("widget").include_query_params(
                shop_id=shop_id, city_katottg="UA56060470010041018"
            )
        ),
        has_key=shop.integration_key_hash is not None,
        can_manage_key=await auth.can_manage_shop_key(account.id, shop_id),
    )


@router.post("/integration/key")
async def issue_integration_key(
    data: KeyRequest, response: Response, account: StaffDep, auth: AuthServiceDep
) -> KeyReceipt:
    key = await auth.issue_shop_key(account.id, replace=data.replace)
    response.headers["Cache-Control"] = "no-store"
    return KeyReceipt(key=key)
