"""Request and response schemas of partner applications."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    HttpUrl,
    SecretStr,
    StringConstraints,
    field_validator,
)

from parcel_routing.shared.origin import BrowserOrigin


class PartnerApplicationInput(BaseModel):
    shop_name: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=255, pattern=r"^[^\x00]*$"
        ),
    ]
    website_url: HttpUrl
    email: Annotated[EmailStr, Field(max_length=254)]
    comment: (
        Annotated[
            str,
            StringConstraints(
                strip_whitespace=True, max_length=2000, pattern=r"^[^\x00]*$"
            ),
        ]
        | None
    ) = None

    @field_validator("website_url")
    @classmethod
    def validate_website_url(cls, value: HttpUrl) -> HttpUrl:
        if value.username is not None or value.password is not None:
            raise ValueError("Website URL must not contain credentials")
        return value


class PartnerApplicationReceipt(BaseModel):
    id: UUID
    status: Literal["pending"]


class ApplicationReview(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    shop_name: str
    website_url: str
    email: str
    comment: str | None
    status: Literal["pending", "invited", "active"]
    created_at: datetime
    checkout_origin: str | None
    invite_expires_at: datetime | None


class ApplicationReviewPage(BaseModel):
    items: list[ApplicationReview]
    next_offset: int | None


class InviteRequest(BaseModel):
    checkout_origin: BrowserOrigin
    resend: bool = False

    @field_validator("checkout_origin")
    @classmethod
    def validate_origin_length(cls, value: BrowserOrigin) -> BrowserOrigin:
        if len(str(value)) > 2083:
            raise ValueError("Origin exceeds 2083 characters")
        return value


class InviteReceipt(BaseModel):
    token: str
    expires_at: datetime


class InviteAcceptance(BaseModel):
    token: SecretStr
    password: SecretStr
