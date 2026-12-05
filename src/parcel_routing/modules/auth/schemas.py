from uuid import UUID

from pydantic import BaseModel


class IntegrationInfo(BaseModel):
    shop_id: UUID
    allowed_origin: str | None
    widget_url: str
    has_key: bool
    can_manage_key: bool


class KeyRequest(BaseModel):
    replace: bool = False


class KeyReceipt(BaseModel):
    key: str
