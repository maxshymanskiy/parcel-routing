from fastapi import APIRouter, HTTPException, Response, status

from parcel_routing.dependencies import SessionDep

from .dependencies import OrderProtectionDep, ShopKeyHashDep, unauthorized_shop
from .schemas import OrderCancellation, OrderReceipt, OrderSubmission
from .service import (
    DeliverySelectionUnavailable,
    OrderConflict,
    OrderProtectionUnavailable,
    UnknownShopKey,
    cancel_order,
    submit_order,
)

router = APIRouter(prefix="/api/v1/orders", tags=["partner orders"])


@router.post(
    "", status_code=status.HTTP_201_CREATED, responses={200: {"model": OrderReceipt}}
)
async def accept_purchase(
    submission: OrderSubmission,
    response: Response,
    session: SessionDep,
    key_hash: ShopKeyHashDep,
    protection: OrderProtectionDep,
) -> OrderReceipt:
    try:
        receipt, accepted_now = await submit_order(
            session, key_hash, submission, protection
        )
    except UnknownShopKey:
        raise unauthorized_shop() from None
    except DeliverySelectionUnavailable:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "DELIVERY_SELECTION_UNAVAILABLE"
        ) from None
    except OrderConflict:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "ORDER_SUBMISSION_CONFLICT"
        ) from None
    except OrderProtectionUnavailable:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "ORDER_INTAKE_UNAVAILABLE"
        ) from None

    if not accepted_now:
        response.status_code = status.HTTP_200_OK
    return receipt


@router.post("/cancellations")
async def cancel_purchase(
    cancellation: OrderCancellation, session: SessionDep, key_hash: ShopKeyHashDep
) -> OrderReceipt:
    try:
        return await cancel_order(session, key_hash, cancellation.external_order_id)
    except UnknownShopKey:
        raise unauthorized_shop() from None
