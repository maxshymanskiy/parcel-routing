from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class DeliveryDraftCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shop_id: UUID
    pickup_point_id: UUID


class DeliveryDraftReceipt(BaseModel):
    delivery_id: UUID
    expires_at: datetime
