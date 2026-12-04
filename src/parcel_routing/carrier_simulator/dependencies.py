from secrets import compare_digest
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Request

from parcel_routing.shipment_registration.wire import OPERATION_HEADER

from .config import SimulatorSettings
from .repository import SimulatorRepository


def get_settings(request: Request) -> SimulatorSettings:
    return request.app.state.settings


def get_repository(request: Request) -> SimulatorRepository:
    return request.app.state.repository


def authorize_shop(settings: SimulatorSettings, key: str | None) -> UUID:
    if key:
        for shop_id, expected_key in settings.shop_keys.items():
            if compare_digest(key.encode(), expected_key.get_secret_value().encode()):
                return shop_id
    raise HTTPException(status_code=401, detail="INVALID_TEST_CREDENTIALS")


def bearer_token(authorization: str | None) -> str | None:
    scheme, _, token = (authorization or "").partition(" ")
    return token if scheme.lower() == "bearer" else None


type SettingsDep = Annotated[SimulatorSettings, Depends(get_settings)]
type RepositoryDep = Annotated[SimulatorRepository, Depends(get_repository)]
type OperationId = Annotated[UUID, Header(alias=OPERATION_HEADER)]
type Authorization = Annotated[str | None, Header()]
