from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from parcel_routing.modules.auth.dependencies import CabinetShopDep

from .dependencies import BatchServiceDep
from .schemas import (
    AddBatchOrders,
    BatchPage,
    BatchSnapshot,
    ChangeBatchStrategy,
    CreateBatch,
)

router = APIRouter(prefix="/api/v1/cabinet/batches", tags=["cabinet"])


@router.get("")
async def get_batches(shop_id: CabinetShopDep, service: BatchServiceDep) -> BatchPage:
    return await service.list_batches(shop_id)


@router.post("", status_code=status.HTTP_201_CREATED)
async def post_batch(
    request: CreateBatch, shop_id: CabinetShopDep, service: BatchServiceDep
) -> BatchSnapshot:
    return await service.create_batch(shop_id, request)


@router.get("/{batch_id}")
async def get_batch_detail(
    batch_id: UUID, shop_id: CabinetShopDep, service: BatchServiceDep
) -> BatchSnapshot:
    return await service.read_batch(shop_id, batch_id)


@router.post("/{batch_id}/orders")
async def post_batch_orders(
    batch_id: UUID,
    request: AddBatchOrders,
    shop_id: CabinetShopDep,
    service: BatchServiceDep,
) -> BatchSnapshot:
    return await service.add_orders(shop_id, batch_id, request)


@router.patch("/{batch_id}")
async def patch_batch(
    batch_id: UUID,
    request: ChangeBatchStrategy,
    shop_id: CabinetShopDep,
    service: BatchServiceDep,
) -> BatchSnapshot:
    return await service.change_strategy(shop_id, batch_id, request)


@router.delete("/{batch_id}/orders/{order_id}")
async def delete_batch_order(
    batch_id: UUID,
    order_id: UUID,
    revision: Annotated[int, Query(ge=0, le=2**31 - 1)],
    shop_id: CabinetShopDep,
    service: BatchServiceDep,
) -> BatchSnapshot:
    return await service.remove_order(shop_id, batch_id, order_id, revision)
