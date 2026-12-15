"""Database table of shipment registrations."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from parcel_routing.core.database import Base


class ShipmentRegistration(Base):
    __tablename__ = "shipment_registration"
    __table_args__ = (
        UniqueConstraint(
            "route_lock_id",
            "carrier_code",
            "point_id",
            "service_code",
            name="uq_shipment_registration_route",
        ),
        CheckConstraint(
            "status IN ('pending','unknown','rejected','issued')",
            name="ck_shipment_registration_status",
        ),
        CheckConstraint(
            "(status = 'issued') = (tracking_number IS NOT NULL)",
            name="ck_shipment_registration_tracking",
        ),
        CheckConstraint(
            "num_nonnulls(attempt_id, lease_until) IN (0, 2)",
            name="ck_shipment_registration_attempt",
        ),
        CheckConstraint(
            "cardinality(parcel_ids) > 0", name="ck_shipment_registration_parcels"
        ),
    )

    # The primary key is also the simulator's stable operation ID.
    id: Mapped[UUID] = mapped_column(primary_key=True)
    batch_id: Mapped[UUID] = mapped_column(ForeignKey("batch.id"), index=True)
    shop_id: Mapped[UUID] = mapped_column(ForeignKey("shop.id"))
    order_id: Mapped[UUID] = mapped_column(ForeignKey("shop_order.id"))
    route_lock_id: Mapped[UUID] = mapped_column(ForeignKey("route_lock.id"))
    carrier_code: Mapped[str] = mapped_column(String(30))
    point_id: Mapped[UUID] = mapped_column(ForeignKey("pickup_point.id"))
    service_code: Mapped[str] = mapped_column(String(60))
    parcel_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid()))
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    status: Mapped[str] = mapped_column(String(12))
    tracking_number: Mapped[str | None] = mapped_column(String(100))
    error_code: Mapped[str | None] = mapped_column(String(60))
    attempt_id: Mapped[UUID | None]
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
