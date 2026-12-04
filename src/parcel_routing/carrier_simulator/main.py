from secrets import compare_digest
from typing import Annotated
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from parcel_routing.shipment_registration.wire import (
    MEEST_PATH,
    NOVA_POSHTA_PATH,
    RECONCILIATION_PATH,
    UKRPOSHTA_PATH,
    CarrierCode,
    MeestRequest,
    NovaPoshtaRequest,
    UkrposhtaRequest,
)

from .config import SimulatorSettings
from .dependencies import (
    Authorization,
    OperationId,
    RepositoryDep,
    SettingsDep,
    authorize_shop,
    bearer_token,
)
from .repository import OperationConflict, Registration, SimulatorRepository


async def invalid_request(
    _request: Request, _exception: RequestValidationError
) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": "INVALID_FIELDS"})


async def operation_conflict(
    _request: Request, _exception: OperationConflict
) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": "OPERATION_ID_CONFLICT"})


def create_app(settings: SimulatorSettings | None = None) -> FastAPI:
    config = settings if settings is not None else SimulatorSettings()
    app = FastAPI(title="Parcel Routing carrier sandbox")
    app.state.settings = config
    app.state.repository = SimulatorRepository(config.database_path)
    app.add_exception_handler(RequestValidationError, invalid_request)
    app.add_exception_handler(OperationConflict, operation_conflict)

    @app.post(NOVA_POSHTA_PATH)
    def create_nova_poshta(
        request: NovaPoshtaRequest,
        operation_id: OperationId,
        settings: SettingsDep,
        repository: RepositoryDep,
    ) -> dict:
        shop_id = authorize_shop(settings, request.api_key.get_secret_value())
        properties = request.properties
        if properties.seats != len(properties.places):
            raise HTTPException(status_code=422, detail="INVALID_FIELDS")
        number = repository.issue_number(
            Registration(shop_id, "novaposhta", operation_id),
            properties.model_dump_json(),
        )
        return {
            "success": True,
            "data": [{"Ref": str(operation_id), "IntDocNumber": number}],
            "errors": [],
        }

    @app.post(UKRPOSHTA_PATH, status_code=201)
    def create_ukrposhta(
        request: UkrposhtaRequest,
        operation_id: OperationId,
        settings: SettingsDep,
        repository: RepositoryDep,
        authorization: Authorization = None,
        token: Annotated[str | None, Query()] = None,
    ) -> dict:
        expected = settings.ukrposhta_bearer.get_secret_value().encode()
        bearer = bearer_token(authorization)
        if not bearer or not compare_digest(bearer.encode(), expected):
            raise HTTPException(status_code=401, detail="INVALID_TEST_CREDENTIALS")
        shop_id = authorize_shop(settings, token)
        number = repository.issue_number(
            Registration(shop_id, "ukrposhta", operation_id), request.model_dump_json()
        )
        return {"uuid": str(operation_id), "barcode": number}

    @app.post(MEEST_PATH)
    def create_meest(
        request: MeestRequest,
        operation_id: OperationId,
        settings: SettingsDep,
        repository: RepositoryDep,
        token: Annotated[str | None, Header()] = None,
    ) -> dict:
        shop_id = authorize_shop(settings, token)
        number = repository.issue_number(
            Registration(shop_id, "meest", operation_id), request.model_dump_json()
        )
        return {
            "status": "OK",
            "result": {"parcelID": str(operation_id), "barCode": number},
        }

    @app.get(RECONCILIATION_PATH + "/{carrier_code}/{operation_id}")
    def read_registration(
        carrier_code: CarrierCode,
        operation_id: UUID,
        settings: SettingsDep,
        repository: RepositoryDep,
        authorization: Authorization = None,
    ) -> dict[str, str]:
        shop_id = authorize_shop(settings, bearer_token(authorization))
        number = repository.read_number(
            Registration(shop_id, carrier_code, operation_id)
        )
        if number is None:
            raise HTTPException(status_code=404, detail="OPERATION_NOT_FOUND")
        return {"tracking_number": number}

    return app
