from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from parcel_routing.dependencies import SessionDep

from .crud import get_packing, list_new_orders, save_packing, start_preparation
from .dependencies import CabinetShopDep, cabinet_backend, fastapi_users
from .schemas import NewOrderPage, PackingSnapshot, PackingUpdate, WorkQueue

router = APIRouter(prefix="/api/v1/cabinet", tags=["cabinet"])
router.include_router(fastapi_users.get_auth_router(cabinet_backend), prefix="/auth")


@router.get("/orders")
async def get_new_orders(
    shop_id: CabinetShopDep,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
    state: WorkQueue = "accepted",
) -> NewOrderPage:
    return await list_new_orders(
        session, shop_id, limit=limit, offset=offset, state=state
    )


@router.post("/orders/{order_id}/preparation")
async def move_to_preparation(
    order_id: UUID, shop_id: CabinetShopDep, session: SessionDep
) -> PackingSnapshot:
    return await start_preparation(session, shop_id, order_id)


@router.get("/orders/{order_id}/parcels")
async def get_order_parcels(
    order_id: UUID, shop_id: CabinetShopDep, session: SessionDep
) -> PackingSnapshot:
    return await get_packing(session, shop_id, order_id)


@router.put("/orders/{order_id}/parcels")
async def put_order_parcels(
    order_id: UUID, update: PackingUpdate, shop_id: CabinetShopDep, session: SessionDep
) -> PackingSnapshot:
    return await save_packing(session, shop_id, order_id, update)
