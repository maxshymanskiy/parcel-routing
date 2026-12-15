"""Database tables of the planning decisions of a batch.

A decision, a route lock and a plan version belong to one batch and one revision of its
packing. At most one route lock per order is active (not released) at a time.
"""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from parcel_routing.core.database import Base


class OrderDecision(Base):
    """What the buyer answered about an alternative; numbered per order, never edited."""

    __tablename__ = "order_decision"
    __table_args__ = (
        UniqueConstraint("order_id", "number", name="uq_order_decision_number"),
        CheckConstraint(
            "kind IN ('approved', 'required', 'declined')",
            name="ck_order_decision_kind",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("shop_order.id"))
    batch_id: Mapped[UUID] = mapped_column(ForeignKey("batch.id"))
    author_id: Mapped[UUID] = mapped_column(ForeignKey("staff_account.id"))
    number: Mapped[int]
    kind: Mapped[str] = mapped_column(String(12))
    packing_revision: Mapped[int]
    option: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class RouteLock(Base):
    """Planned assignments of an order that the manager froze; released, never deleted."""

    __tablename__ = "route_lock"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shop.id"))
    order_id: Mapped[UUID] = mapped_column(ForeignKey("shop_order.id"))
    batch_id: Mapped[UUID] = mapped_column(ForeignKey("batch.id"), index=True)
    author_id: Mapped[UUID] = mapped_column(ForeignKey("staff_account.id"))
    decision_id: Mapped[UUID | None] = mapped_column(ForeignKey("order_decision.id"))
    packing_revision: Mapped[int]
    assignments: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


Index(
    "uq_route_lock_active_order",
    RouteLock.order_id,
    unique=True,
    postgresql_where=text("released_at IS NULL"),
)


class PlanVersion(Base):
    """A confirmed plan snapshot, unique per batch revision and plan digest."""

    __tablename__ = "plan_version"
    __table_args__ = (
        UniqueConstraint(
            "batch_id", "revision", "digest", name="uq_plan_version_snapshot"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    batch_id: Mapped[UUID] = mapped_column(ForeignKey("batch.id"))
    author_id: Mapped[UUID] = mapped_column(ForeignKey("staff_account.id"))
    revision: Mapped[int]
    digest: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
