from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from parcel_routing.core.database import Base


class PartnerApplication(Base):
    __tablename__ = "partner_application"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    shop_name: Mapped[str] = mapped_column(String(255))
    website_url: Mapped[str] = mapped_column(String(2083))
    email: Mapped[str] = mapped_column(String(254))
    comment: Mapped[str | None] = mapped_column(String(2000))
    status: Mapped[str] = mapped_column(String(32), server_default="pending")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
