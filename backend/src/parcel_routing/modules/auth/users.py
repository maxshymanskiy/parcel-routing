"""FastAPI Users glue: the staff user database and manager.

Accounts are created inside the caller's transaction, not committed here.
"""

from typing import Any
from uuid import UUID

from fastapi_users import BaseUserManager, UUIDIDMixin
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.core.security import password_helper

from .models import StaffAccount
from .repository import AuthRepository


class StaffUserDatabase(SQLAlchemyUserDatabase[StaffAccount, UUID]):
    """User storage over ``staff_account``.

    With ``cabinet_only``, an account without an active shop is not found, unless it
    is a service operator. Logging in through the cabinet therefore fails for it.
    """

    def __init__(self, session: AsyncSession, *, cabinet_only: bool) -> None:
        super().__init__(session, StaffAccount)
        self.repository = AuthRepository(session)
        self.cabinet_only = cabinet_only

    async def get_by_email(self, email: str) -> StaffAccount | None:
        # FastAPI Users passes the OAuth2 username to this lookup.
        account = await self.repository.staff_by_login(email)
        if (
            self.cabinet_only
            and account is not None
            and not account.is_service_operator
            and await self.repository.active_shop_id(account.id) is None
        ):
            return None
        return account

    async def create(self, create_dict: dict[str, Any]) -> StaffAccount:
        account = StaffAccount(
            login=create_dict["email"], password_hash=create_dict["hashed_password"]
        )
        # Invitation acceptance and operator provisioning own the transaction.
        self.session.add(account)
        await self.session.flush()
        return account


class StaffUserManager(UUIDIDMixin, BaseUserManager[StaffAccount, UUID]):
    pass


def staff_user_manager(
    session: AsyncSession, *, cabinet_only: bool = False
) -> StaffUserManager:
    return StaffUserManager(
        StaffUserDatabase(session, cabinet_only=cabinet_only),
        password_helper=password_helper,
    )
