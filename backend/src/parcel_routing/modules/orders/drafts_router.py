"""Public route that records a buyer's pickup point choice as a draft."""

from fastapi import APIRouter, status

from .dependencies import OrderServiceDep
from .schemas import DeliveryDraftCreate, DeliveryDraftReceipt

router = APIRouter(prefix="/api/v1/delivery-selections", tags=["delivery selections"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_selection(
    selection: DeliveryDraftCreate, service: OrderServiceDep
) -> DeliveryDraftReceipt:
    return await service.create_delivery_draft(selection)
