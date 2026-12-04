from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from parcel_routing.delivery_drafts.crud import DraftSelectionUnavailable
from parcel_routing.partner_api.crud import (
    DeliverySelectionUnavailable,
    OrderConflict,
    OrderProtectionUnavailable,
    UnknownShopKey,
)

ERROR_RESPONSES = {
    DraftSelectionUnavailable: (
        status.HTTP_404_NOT_FOUND,
        "DELIVERY_SELECTION_UNAVAILABLE",
    ),
    DeliverySelectionUnavailable: (
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "DELIVERY_SELECTION_UNAVAILABLE",
    ),
    OrderConflict: (status.HTTP_409_CONFLICT, "ORDER_SUBMISSION_CONFLICT"),
    OrderProtectionUnavailable: (
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "ORDER_INTAKE_UNAVAILABLE",
    ),
    UnknownShopKey: (status.HTTP_401_UNAUTHORIZED, "INVALID_SHOP_KEY"),
}


async def handle_order_error(_request: Request, error: Exception) -> JSONResponse:
    status_code, detail = ERROR_RESPONSES[type(error)]
    headers = (
        {"WWW-Authenticate": "Bearer"} if isinstance(error, UnknownShopKey) else None
    )
    return JSONResponse(
        status_code=status_code, content={"detail": detail}, headers=headers
    )


def register_error_handlers(app: FastAPI) -> None:
    for error_type in ERROR_RESPONSES:
        app.add_exception_handler(error_type, handle_order_error)
