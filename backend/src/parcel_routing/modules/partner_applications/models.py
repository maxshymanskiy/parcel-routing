"""The stored partner application."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from parcel_routing.core.database import Base


class PartnerApplication(Base):
    __tablename__ = "partner_application"
    __table_args__ = (
        UniqueConstraint("invite_token_hash", name="uq_partner_application_invite"),
        UniqueConstraint("shop_id", name="uq_partner_application_shop"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    shop_name: Mapped[str] = mapped_column(String(255))
    website_url: Mapped[str] = mapped_column(String(2083))
    email: Mapped[str] = mapped_column(String(254))
    comment: Mapped[str | None] = mapped_column(String(2000))
    status: Mapped[str] = mapped_column(String(32), server_default="pending")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    checkout_origin: Mapped[str | None] = mapped_column(String(2083))
    invite_token_hash: Mapped[str | None] = mapped_column(String(64))
    invite_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    shop_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("shop.id", name="fk_partner_application_shop")
    )
