"""Partner API routes: accepting and cancelling the shop's purchases."""

from fastapi import APIRouter, Response, status

from parcel_routing.modules.auth.dependencies import ShopKeyHashDep

from .dependencies import OrderProtectionDep, OrderServiceDep
from .schemas import OrderCancellation, OrderReceipt, OrderSubmission

router = APIRouter(prefix="/api/v1/orders", tags=["partner orders"])


@router.post(
    "", status_code=status.HTTP_201_CREATED, responses={200: {"model": OrderReceipt}}
)
async def accept_purchase(
    submission: OrderSubmission,
    response: Response,
    service: OrderServiceDep,
    key_hash: ShopKeyHashDep,
    protection: OrderProtectionDep,
) -> OrderReceipt:
    receipt, accepted_now = await service.submit_order(key_hash, submission, protection)
    if not accepted_now:
        response.status_code = status.HTTP_200_OK
    return receipt


@router.post("/cancellations")
async def cancel_purchase(
    cancellation: OrderCancellation, service: OrderServiceDep, key_hash: ShopKeyHashDep
) -> OrderReceipt:
    return await service.cancel_order(key_hash, cancellation.external_order_id)
