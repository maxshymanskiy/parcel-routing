from datetime import datetime
from typing import ClassVar
from uuid import UUID, uuid4

from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyBaseAccessTokenTable
from geoalchemy2 import Geography
from geoalchemy2.elements import WKBElement
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
    true,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, synonym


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


class Carrier(Base):
    __tablename__ = "carrier"
    __table_args__ = (
        UniqueConstraint("adapter_code", name="uq_carrier_adapter_code"),
        UniqueConstraint(
            "delengine_company_id", name="uq_carrier_delengine_company_id"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    adapter_code: Mapped[str] = mapped_column(Text)
    delengine_company_id: Mapped[UUID]


class PickupPoint(Base):
    __tablename__ = "pickup_point"
    __table_args__ = (
        UniqueConstraint(
            "source", "carrier_id", "external_id", name="uq_pickup_point_source_id"
        ),
        CheckConstraint("max_weight_g > 0", name="ck_pickup_point_positive_weight"),
        CheckConstraint("max_length_mm > 0", name="ck_pickup_point_positive_length"),
        CheckConstraint("max_width_mm > 0", name="ck_pickup_point_positive_width"),
        CheckConstraint("max_height_mm > 0", name="ck_pickup_point_positive_height"),
        Index("ix_pickup_point_location_gist", "location", postgresql_using="gist"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    carrier_id: Mapped[UUID] = mapped_column(ForeignKey("carrier.id"))
    source: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str] = mapped_column(Text)
    city_katottg: Mapped[str] = mapped_column(Text)
    point_type: Mapped[str] = mapped_column(Text)
    number: Mapped[str | None] = mapped_column(Text)
    address: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool]
    location: Mapped[WKBElement | None] = mapped_column(
        Geography(geometry_type="POINT", srid=4326, spatial_index=False)
    )
    max_weight_g: Mapped[int | None]
    max_length_mm: Mapped[int | None]
    max_width_mm: Mapped[int | None]
    max_height_mm: Mapped[int | None]
    snapshot_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Batch(Base):
    __tablename__ = "batch"
    __table_args__ = (
        UniqueConstraint("id", "shop_id", name="uq_batch_id_shop"),
        CheckConstraint(
            "strategy IN ('MIN_COST', 'FASTEST')", name="ck_batch_strategy"
        ),
        CheckConstraint("revision >= 0", name="ck_batch_revision"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shop.id"), index=True)
    strategy: Mapped[str] = mapped_column(Text, server_default="MIN_COST")
    revision: Mapped[int] = mapped_column(server_default="0")
    is_open: Mapped[bool] = mapped_column(server_default=true())
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ShopOrder(Base):
    __tablename__ = "shop_order"
    __table_args__ = (
        UniqueConstraint("delivery_id", name="uq_shop_order_delivery_id"),
        ForeignKeyConstraint(
            ("current_batch_id", "shop_id"),
            ("batch.id", "batch.shop_id"),
            name="fk_shop_order_current_batch",
        ),
        CheckConstraint(
            "current_batch_id IS NULL OR state = 'preparing'",
            name="ck_shop_order_batch_preparation",
        ),
        UniqueConstraint(
            "shop_id", "external_order_id", name="uq_shop_order_shop_external_id"
        ),
        CheckConstraint(
            "num_nonnulls(delivery_id, initial_pickup_point_id, draft_expires_at) IN (0, 3)",
            name="ck_shop_order_selection",
        ),
        CheckConstraint(
            "num_nonnulls(delivery_payer, allow_alternatives, contact_ciphertext, "
            "submission_fingerprint) IN (0, 4)",
            name="ck_shop_order_submission",
        ),
        CheckConstraint(
            "delivery_payer IN ('STORE', 'CUSTOMER')", name="ck_shop_order_payer"
        ),
        CheckConstraint(
            "(state = 'draft' AND external_order_id IS NULL AND delivery_id IS NOT NULL "
            "AND submission_fingerprint IS NULL) OR "
            "(state IN ('accepted', 'preparing') AND external_order_id IS NOT NULL AND delivery_id IS NOT NULL "
            "AND submission_fingerprint IS NOT NULL) OR "
            "(state = 'cancelled' AND external_order_id IS NOT NULL "
            "AND (submission_fingerprint IS NULL OR delivery_id IS NOT NULL))",
            name="ck_shop_order_state",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shop.id"))
    delivery_id: Mapped[UUID | None]
    initial_pickup_point_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("pickup_point.id")
    )
    draft_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(Text, server_default="draft")
    external_order_id: Mapped[str | None] = mapped_column(String(255))
    delivery_payer: Mapped[str | None] = mapped_column(Text)
    allow_alternatives: Mapped[bool | None]
    contact_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    submission_fingerprint: Mapped[bytes | None] = mapped_column(LargeBinary)
    packing_revision: Mapped[int] = mapped_column(server_default="0")
    current_batch_id: Mapped[UUID | None] = mapped_column(index=True)


class Parcel(Base):
    __tablename__ = "parcel"
    __table_args__ = (
        CheckConstraint("number > 0", name="ck_parcel_number_positive"),
        CheckConstraint("weight_g > 0", name="ck_parcel_weight_positive"),
        CheckConstraint("length_mm > 0", name="ck_parcel_length_positive"),
        CheckConstraint("width_mm > 0", name="ck_parcel_width_positive"),
        CheckConstraint(
            "num_nonnulls(handed_over_at, handed_over_by_account_id) IN (0, 2)",
            name="ck_parcel_handover_actor",
        ),
        CheckConstraint("height_mm > 0", name="ck_parcel_height_positive"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("shop_order.id"), index=True)
    number: Mapped[int]
    weight_g: Mapped[int | None]
    length_mm: Mapped[int | None]
    width_mm: Mapped[int | None]
    height_mm: Mapped[int | None]
    active: Mapped[bool] = mapped_column(server_default=true())
    handed_over_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    handed_over_by_account_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("staff_account.id", name="fk_parcel_handover_staff_account")
    )


Index(
    "uq_parcel_active_order_number",
    Parcel.order_id,
    Parcel.number,
    unique=True,
    postgresql_where=text("active"),
)
