from fastapi import APIRouter, status

from parcel_routing.dependencies import SessionDep

from .crud import create_delivery_draft
from .schemas import DeliveryDraftCreate, DeliveryDraftReceipt

router = APIRouter(prefix="/api/v1/delivery-selections", tags=["delivery selections"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_selection(
    selection: DeliveryDraftCreate, session: SessionDep
) -> DeliveryDraftReceipt:
    return await create_delivery_draft(session, selection)
