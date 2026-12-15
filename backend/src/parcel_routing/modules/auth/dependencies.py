"""Who is calling: cabinet sessions, shop keys and service operators.

The cabinet logs in through FastAPI Users with a cookie that holds a database-backed
access token. Partner API calls instead send a shop key as a bearer token.
"""

from typing import Annotated
from uuid import UUID

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials
from fastapi_users import FastAPIUsers
from fastapi_users.authentication import AuthenticationBackend
from fastapi_users.authentication.strategy.db import DatabaseStrategy
from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyAccessTokenDatabase

from parcel_routing.core.config import settings
from parcel_routing.core.security import (
    hash_shop_key,
    partner_bearer,
    session_cookie,
)
from parcel_routing.dependencies import SessionDep

from .exceptions import ServiceAccessUnavailable, UnknownShopKey
from .models import CabinetAccessToken, StaffAccount
from .service import AuthService
from .users import StaffUserManager, staff_user_manager

SESSION_LIFETIME_SECONDS = 24 * 60 * 60
SESSION_COOKIE_NAME = "parcel_routing_cabinet"


def get_staff_user_manager(session: SessionDep) -> StaffUserManager:
    return staff_user_manager(session, cabinet_only=True)


def get_database_strategy(
    session: SessionDep,
) -> DatabaseStrategy[StaffAccount, UUID, CabinetAccessToken]:
    return DatabaseStrategy(
        SQLAlchemyAccessTokenDatabase(session, CabinetAccessToken),
        lifetime_seconds=SESSION_LIFETIME_SECONDS,
    )


def get_auth_service(session: SessionDep) -> AuthService:
    return AuthService(session)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


cabinet_backend = AuthenticationBackend(
    name="cabinet-cookie",
    transport=session_cookie(
        name=SESSION_COOKIE_NAME,
        lifetime=SESSION_LIFETIME_SECONDS,
        path="/api/v1/cabinet",
        secure=settings.cabinet_cookie_secure,
    ),
    get_strategy=get_database_strategy,
)
fastapi_users = FastAPIUsers[StaffAccount, UUID](
    get_staff_user_manager, [cabinet_backend]
)
StaffDep = Annotated[StaffAccount, Depends(fastapi_users.current_user(active=True))]


async def get_cabinet_shop(account: StaffDep, auth: AuthServiceDep) -> UUID:
    """The shop of the logged-in account; no active shop is a 403."""
    return await auth.require_active_shop(account.id)


CabinetShopDep = Annotated[UUID, Depends(get_cabinet_shop)]


def get_shop_key_hash(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(partner_bearer)
    ],
) -> str:
    """The hash of the bearer shop key; a missing key is a 401."""
    if credentials is None:
        raise UnknownShopKey
    return hash_shop_key(credentials.credentials)


ShopKeyHashDep = Annotated[str, Depends(get_shop_key_hash)]


async def get_service_operator(account: StaffDep) -> StaffAccount:
    if not account.is_service_operator:
        raise ServiceAccessUnavailable
    return account


ServiceOperatorDep = Annotated[StaffAccount, Depends(get_service_operator)]
