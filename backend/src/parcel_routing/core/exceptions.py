"""HTTP error responses of the domain exceptions.

Every business exception maps to one status code and one stable ``detail`` code in
:data:`ERROR_RESPONSES`; :func:`register_error_handlers` installs a handler for
each. Exceptions are raised by services and carry no data of their own.
"""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from parcel_routing.modules.auth.exceptions import (
    CabinetAccessUnavailable,
    ServiceAccessUnavailable,
    ShopKeyManagementUnavailable,
    ShopKeyStateChanged,
    UnknownShopKey,
)
from parcel_routing.modules.orders.batches.exceptions import (
    BatchClosed,
    BatchNotFound,
    BatchOrderNotFound,
    BatchRevisionConflict,
    OrderAlreadyHandedOver,
    OrderAlreadyInBatch,
    OrderNotReady,
    OrderRouteLocked,
)
from parcel_routing.modules.orders.exceptions import (
    DeliverySelectionUnavailable,
    DraftSelectionUnavailable,
    InvalidCurrentParcel,
    InvalidHandoverParcel,
    OrderConflict,
    OrderContactNotFound,
    OrderContactUnavailable,
    OrderNotInPreparation,
    OrderNotReadyForHandover,
    OrderProtectionUnavailable,
    PackingRevisionConflict,
    WorkOrderNotFound,
)
from parcel_routing.modules.orders.plans.exceptions import (
    CoverageAcknowledgementRequired,
    IncompletePlan,
    PlanningConflict,
    PlanVersionNotFound,
)
from parcel_routing.modules.orders.shipments.exceptions import (
    ShipmentSelectionUnavailable,
)
from parcel_routing.modules.partner_applications.exceptions import (
    ApplicationNotFound,
    ApplicationStateChanged,
    InvalidInvitePassword,
    InviteUnavailable,
    OwnerLoginUnavailable,
)

#: Status code and ``detail`` code returned for each domain exception.
ERROR_RESPONSES = {
    ApplicationNotFound: (status.HTTP_404_NOT_FOUND, "APPLICATION_NOT_FOUND"),
    ApplicationStateChanged: (status.HTTP_409_CONFLICT, "APPLICATION_STATE_CHANGED"),
    InvalidInvitePassword: (
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "INVALID_INVITE_PASSWORD",
    ),
    InviteUnavailable: (status.HTTP_410_GONE, "INVITE_UNAVAILABLE"),
    OwnerLoginUnavailable: (status.HTTP_409_CONFLICT, "OWNER_LOGIN_UNAVAILABLE"),
    ServiceAccessUnavailable: (status.HTTP_403_FORBIDDEN, "SERVICE_ACCESS_UNAVAILABLE"),
    ShopKeyManagementUnavailable: (
        status.HTTP_403_FORBIDDEN,
        "SHOP_KEY_MANAGEMENT_UNAVAILABLE",
    ),
    ShopKeyStateChanged: (status.HTTP_409_CONFLICT, "SHOP_KEY_STATE_CHANGED"),
    CabinetAccessUnavailable: (status.HTTP_403_FORBIDDEN, "CABINET_ACCESS_UNAVAILABLE"),
    OrderContactNotFound: (status.HTTP_404_NOT_FOUND, "ORDER_CONTACT_NOT_FOUND"),
    OrderContactUnavailable: (
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "ORDER_CONTACT_UNAVAILABLE",
    ),
    ShipmentSelectionUnavailable: (
        status.HTTP_409_CONFLICT,
        "SHIPMENT_SELECTION_UNAVAILABLE",
    ),
    OrderRouteLocked: (status.HTTP_409_CONFLICT, "ORDER_LOCKED"),
    PlanningConflict: (status.HTTP_409_CONFLICT, "PLAN_CONFLICT"),
    IncompletePlan: (status.HTTP_409_CONFLICT, "INCOMPLETE_PLAN"),
    CoverageAcknowledgementRequired: (
        status.HTTP_409_CONFLICT,
        "COVERAGE_ACKNOWLEDGEMENT_REQUIRED",
    ),
    PlanVersionNotFound: (status.HTTP_404_NOT_FOUND, "PLAN_VERSION_NOT_FOUND"),
    BatchNotFound: (status.HTTP_404_NOT_FOUND, "BATCH_NOT_FOUND"),
    BatchOrderNotFound: (status.HTTP_404_NOT_FOUND, "BATCH_ORDER_NOT_FOUND"),
    BatchClosed: (status.HTTP_409_CONFLICT, "BATCH_CLOSED"),
    BatchRevisionConflict: (status.HTTP_409_CONFLICT, "BATCH_REVISION_CONFLICT"),
    OrderAlreadyInBatch: (status.HTTP_409_CONFLICT, "ORDER_ALREADY_IN_BATCH"),
    OrderAlreadyHandedOver: (status.HTTP_409_CONFLICT, "ORDER_ALREADY_HANDED_OVER"),
    OrderNotReady: (status.HTTP_409_CONFLICT, "ORDER_NOT_READY"),
    OrderNotReadyForHandover: (
        status.HTTP_409_CONFLICT,
        "ORDER_NOT_READY_FOR_HANDOVER",
    ),
    InvalidHandoverParcel: (
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "INVALID_HANDOVER_PARCEL",
    ),
    WorkOrderNotFound: (status.HTTP_404_NOT_FOUND, "ORDER_NOT_FOUND"),
    OrderNotInPreparation: (status.HTTP_409_CONFLICT, "ORDER_NOT_IN_PREPARATION"),
    PackingRevisionConflict: (status.HTTP_409_CONFLICT, "PACKING_REVISION_CONFLICT"),
    InvalidCurrentParcel: (
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "INVALID_CURRENT_PARCEL",
    ),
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
    """Turn a domain exception into its JSON error; a bad shop key adds a challenge."""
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
