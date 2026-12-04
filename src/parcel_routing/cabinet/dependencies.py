from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi_users import BaseUserManager, FastAPIUsers, UUIDIDMixin
from fastapi_users.authentication import AuthenticationBackend, CookieTransport
from fastapi_users.authentication.strategy.db import DatabaseStrategy
from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyAccessTokenDatabase

from parcel_routing.config import settings
from parcel_routing.dependencies import SessionDep
from parcel_routing.models import CabinetAccessToken, StaffAccount

from .crud import StaffUserDatabase, find_active_shop

SESSION_LIFETIME_SECONDS = 24 * 60 * 60
SESSION_COOKIE_NAME = "parcel_routing_cabinet"


class StaffUserManager(UUIDIDMixin, BaseUserManager[StaffAccount, UUID]):
    pass


def get_staff_user_manager(session: SessionDep) -> StaffUserManager:
    return StaffUserManager(StaffUserDatabase(session, StaffAccount))


def get_database_strategy(
    session: SessionDep,
) -> DatabaseStrategy[StaffAccount, UUID, CabinetAccessToken]:
    return DatabaseStrategy(
        SQLAlchemyAccessTokenDatabase(session, CabinetAccessToken),
        lifetime_seconds=SESSION_LIFETIME_SECONDS,
    )


cabinet_backend = AuthenticationBackend(
    name="cabinet-cookie",
    transport=CookieTransport(
        cookie_name=SESSION_COOKIE_NAME,
        cookie_max_age=SESSION_LIFETIME_SECONDS,
        cookie_path="/api/v1/cabinet",
        cookie_secure=settings.cabinet_cookie_secure,
    ),
    get_strategy=get_database_strategy,
)
fastapi_users = FastAPIUsers[StaffAccount, UUID](
    get_staff_user_manager, [cabinet_backend]
)
StaffDep = Annotated[StaffAccount, Depends(fastapi_users.current_user(active=True))]


async def get_cabinet_shop(account: StaffDep, session: SessionDep) -> UUID:
    shop_id = await find_active_shop(session, account.id)
    if shop_id is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "CABINET_ACCESS_UNAVAILABLE")
    return shop_id


CabinetShopDep = Annotated[UUID, Depends(get_cabinet_shop)]
