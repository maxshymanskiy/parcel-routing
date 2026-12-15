"""Shops, staff accounts, cabinet sessions and shop membership.

A shop has at most one active member and an account belongs to at most one active
shop; both rules are partial unique indexes on ``shop_member``.
"""

from datetime import datetime
from typing import ClassVar
from uuid import UUID, uuid4

from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyBaseAccessTokenTable
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, synonym

from parcel_routing.core.database import Base


class Shop(Base):
    __tablename__ = "shop"
    __table_args__ = (
        UniqueConstraint("integration_key_hash", name="uq_shop_integration_key_hash"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(255))
    access_enabled: Mapped[bool] = mapped_column(server_default=false())
    integration_key_hash: Mapped[str | None] = mapped_column(Text)
    widget_origin: Mapped[str | None] = mapped_column(Text)


class StaffAccount(Base):
    """A cabinet or service login in the shape FastAPI Users expects.

    The login is the user's email; ``hashed_password`` and the flags that the
    library reads but this app does not store are provided for compatibility.
    """

    __tablename__ = "staff_account"
    __table_args__ = (UniqueConstraint("login", name="uq_staff_account_login"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    login: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    is_service_operator: Mapped[bool] = mapped_column(server_default=false())
    hashed_password: Mapped[str] = synonym("password_hash")
    is_active: ClassVar[bool] = True
    is_superuser: ClassVar[bool] = False
    is_verified: ClassVar[bool] = False

    @property
    def email(self) -> str:
        return self.login


class CabinetAccessToken(SQLAlchemyBaseAccessTokenTable[UUID], Base):
    __tablename__ = "cabinet_access_token"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("staff_account.id", ondelete="CASCADE")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, server_default=func.now()
    )


class ShopMember(Base):
    __tablename__ = "shop_member"
    __table_args__ = (
        CheckConstraint("role IN ('owner', 'manager')", name="ck_shop_member_role"),
    )

    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shop.id"), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("staff_account.id"), primary_key=True
    )
    role: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(server_default=false())


Index(
    "uq_shop_member_active_shop",
    ShopMember.shop_id,
    unique=True,
    postgresql_where=ShopMember.active,
)
Index(
    "uq_shop_member_active_account",
    ShopMember.account_id,
    unique=True,
    postgresql_where=text("active"),
)
