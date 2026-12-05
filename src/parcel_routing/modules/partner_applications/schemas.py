from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    HttpUrl,
    StringConstraints,
    field_validator,
)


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
