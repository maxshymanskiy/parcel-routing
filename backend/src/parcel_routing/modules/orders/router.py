"""Cabinet routes for the manager's work queues, packing and handover."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from parcel_routing.modules.auth.dependencies import CabinetShopDep, StaffDep

from .dependencies import OrderServiceDep
from .schemas import (
    HandoverProgress,
    HandoverUpdate,
    NewOrderPage,
    PackingSnapshot,
    PackingUpdate,
    PreparationUpdate,
    PreparingOrderPage,
    SentOrderPage,
    TransferOrderPage,
    WorkQueue,
)

router = APIRouter(prefix="/api/v1/cabinet", tags=["cabinet"])


@router.get("/orders")
async def get_new_orders(
    shop_id: CabinetShopDep,
    service: OrderServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
    state: WorkQueue = "accepted",
) -> NewOrderPage | PreparingOrderPage | TransferOrderPage | SentOrderPage:
    return await service.list_work_orders(
        shop_id, limit=limit, offset=offset, state=state
    )


@router.post("/orders/{order_id}/preparation")
async def move_to_preparation(
    order_id: UUID,
    shop_id: CabinetShopDep,
    service: OrderServiceDep,
    update: PreparationUpdate | None = None,
) -> PackingSnapshot:
    return await service.start_preparation(
        shop_id,
        order_id,
        batch_id=update.batch_id if update else None,
        batch_revision=update.batch_revision if update else None,
    )


@router.get("/orders/{order_id}/parcels")
async def get_order_parcels(
    order_id: UUID, shop_id: CabinetShopDep, service: OrderServiceDep
) -> PackingSnapshot:
    return await service.get_packing(shop_id, order_id)


@router.put("/orders/{order_id}/parcels")
async def put_order_parcels(
    order_id: UUID,
    update: PackingUpdate,
    shop_id: CabinetShopDep,
    service: OrderServiceDep,
) -> PackingSnapshot:
    return await service.save_packing(shop_id, order_id, update)


@router.post("/orders/{order_id}/handover")
async def confirm_handover(
    order_id: UUID,
    update: HandoverUpdate,
    shop_id: CabinetShopDep,
    account: StaffDep,
    service: OrderServiceDep,
) -> HandoverProgress:
    return await service.record_handover(shop_id, order_id, account.id, update)
