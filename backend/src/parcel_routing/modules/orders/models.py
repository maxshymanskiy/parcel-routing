"""Tables of shops' purchases: batches, orders, their lines and boxes."""

from datetime import datetime
from uuid import UUID, uuid4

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
    func,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from parcel_routing.core.database import Base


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


class OrderItem(Base):
    """A line of the purchase as the shop submitted it; the packing list."""

    __tablename__ = "shop_order_item"
    __table_args__ = (
        UniqueConstraint("order_id", "position", name="uq_shop_order_item_position"),
        CheckConstraint("position > 0", name="ck_shop_order_item_position"),
        CheckConstraint("quantity > 0", name="ck_shop_order_item_quantity"),
        CheckConstraint("unit_price_kop >= 0", name="ck_shop_order_item_price"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("shop_order.id"), index=True)
    position: Mapped[int]
    name: Mapped[str] = mapped_column(String(255))
    quantity: Mapped[int]
    unit_price_kop: Mapped[int]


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
