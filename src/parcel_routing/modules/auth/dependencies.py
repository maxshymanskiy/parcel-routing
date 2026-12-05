from typing import Annotated
from uuid import UUID

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials
from fastapi_users import BaseUserManager, FastAPIUsers, UUIDIDMixin
from fastapi_users.authentication import AuthenticationBackend
from fastapi_users.authentication.strategy.db import DatabaseStrategy
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyAccessTokenDatabase

from parcel_routing.core.config import settings
from parcel_routing.core.security import (
    hash_shop_key,
    partner_bearer,
    password_helper,
    session_cookie,
)
from parcel_routing.dependencies import SessionDep

from .exceptions import UnknownShopKey
from .models import CabinetAccessToken, StaffAccount
from .repository import AuthRepository
from .service import AuthService

SESSION_LIFETIME_SECONDS = 24 * 60 * 60
SESSION_COOKIE_NAME = "parcel_routing_cabinet"


class StaffUserDatabase(SQLAlchemyUserDatabase[StaffAccount, UUID]):
    async def get_by_email(self, email: str) -> StaffAccount | None:
        # FastAPI Users passes the OAuth2 username to this adapter's lookup.
        account = await AuthRepository(self.session).staff_by_login(email)
        if (
            account is None
            or await AuthService(self.session).find_active_shop(account.id) is None
        ):
            return None
        return account


class StaffUserManager(UUIDIDMixin, BaseUserManager[StaffAccount, UUID]):
    pass


def get_staff_user_manager(session: SessionDep) -> StaffUserManager:
    return StaffUserManager(
        StaffUserDatabase(session, StaffAccount), password_helper=password_helper
    )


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
    return await auth.require_active_shop(account.id)


CabinetShopDep = Annotated[UUID, Depends(get_cabinet_shop)]


def get_shop_key_hash(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(partner_bearer)
    ],
) -> str:
    if credentials is None:
        raise UnknownShopKey
    return hash_shop_key(credentials.credentials)


ShopKeyHashDep = Annotated[str, Depends(get_shop_key_hash)]
