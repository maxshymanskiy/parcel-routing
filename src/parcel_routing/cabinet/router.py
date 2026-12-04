from typing import Annotated

from fastapi import APIRouter, Query

from parcel_routing.dependencies import SessionDep

from .crud import list_new_orders
from .dependencies import CabinetShopDep, cabinet_backend, fastapi_users
from .schemas import NewOrderPage

router = APIRouter(prefix="/api/v1/cabinet", tags=["cabinet"])
router.include_router(fastapi_users.get_auth_router(cabinet_backend), prefix="/auth")


@router.get("/orders")
async def get_new_orders(
    shop_id: CabinetShopDep,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
) -> NewOrderPage:
    return await list_new_orders(session, shop_id, limit=limit, offset=offset)
