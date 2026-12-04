from fastapi import APIRouter, Response, status

from parcel_routing.dependencies import SessionDep

from .crud import cancel_order, submit_order
from .dependencies import OrderProtectionDep, ShopKeyHashDep
from .schemas import OrderCancellation, OrderReceipt, OrderSubmission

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
    receipt, accepted_now = await submit_order(
        session, key_hash, submission, protection
    )
    if not accepted_now:
        response.status_code = status.HTTP_200_OK
    return receipt


@router.post("/cancellations")
async def cancel_purchase(
    cancellation: OrderCancellation, session: SessionDep, key_hash: ShopKeyHashDep
) -> OrderReceipt:
    return await cancel_order(session, key_hash, cancellation.external_order_id)
