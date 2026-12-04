from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Shop(Base):
    __tablename__ = "shop"
    __table_args__ = (
        UniqueConstraint("integration_key_hash", name="uq_shop_integration_key_hash"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(255))
    access_enabled: Mapped[bool] = mapped_column(server_default=false())
    integration_key_hash: Mapped[str] = mapped_column(Text)


class StaffAccount(Base):
    __tablename__ = "staff_account"
    __table_args__ = (UniqueConstraint("login", name="uq_staff_account_login"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    login: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)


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
    postgresql_where=text("active"),
)
