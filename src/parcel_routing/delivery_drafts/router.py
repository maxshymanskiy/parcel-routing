from fastapi import APIRouter, HTTPException, status

from parcel_routing.dependencies import SessionDep

from .schemas import DeliveryDraftCreate, DeliveryDraftReceipt
from .service import DeliverySelectionUnavailable, create_delivery_draft

router = APIRouter(prefix="/api/v1/delivery-selections", tags=["delivery selections"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_selection(
    selection: DeliveryDraftCreate, session: SessionDep
) -> DeliveryDraftReceipt:
    try:
        return await create_delivery_draft(session, selection)
    except DeliverySelectionUnavailable:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="DELIVERY_SELECTION_UNAVAILABLE",
        ) from None
