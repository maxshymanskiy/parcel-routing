from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from parcel_routing.cabinet.dependencies import CabinetShopDep
from parcel_routing.dependencies import SessionDep

from .crud import (
    add_orders,
    change_strategy,
    create_batch,
    list_batches,
    read_batch,
    remove_order,
)
from .schemas import (
    AddBatchOrders,
    BatchPage,
    BatchSnapshot,
    ChangeBatchStrategy,
    CreateBatch,
)

router = APIRouter(prefix="/api/v1/cabinet/batches", tags=["cabinet"])


@router.get("")
async def get_batches(shop_id: CabinetShopDep, session: SessionDep) -> BatchPage:
    return await list_batches(session, shop_id)


@router.post("", status_code=status.HTTP_201_CREATED)
async def post_batch(
    request: CreateBatch, shop_id: CabinetShopDep, session: SessionDep
) -> BatchSnapshot:
    return await create_batch(session, shop_id, request)


@router.get("/{batch_id}")
async def get_batch_detail(
    batch_id: UUID, shop_id: CabinetShopDep, session: SessionDep
) -> BatchSnapshot:
    return await read_batch(session, shop_id, batch_id)


@router.post("/{batch_id}/orders")
async def post_batch_orders(
    batch_id: UUID,
    request: AddBatchOrders,
    shop_id: CabinetShopDep,
    session: SessionDep,
) -> BatchSnapshot:
    return await add_orders(session, shop_id, batch_id, request)


@router.patch("/{batch_id}")
async def patch_batch(
    batch_id: UUID,
    request: ChangeBatchStrategy,
    shop_id: CabinetShopDep,
    session: SessionDep,
) -> BatchSnapshot:
    return await change_strategy(session, shop_id, batch_id, request)


@router.delete("/{batch_id}/orders/{order_id}")
async def delete_batch_order(
    batch_id: UUID,
    order_id: UUID,
    revision: Annotated[int, Query(ge=0, le=2**31 - 1)],
    shop_id: CabinetShopDep,
    session: SessionDep,
) -> BatchSnapshot:
    return await remove_order(session, shop_id, batch_id, order_id, revision)
