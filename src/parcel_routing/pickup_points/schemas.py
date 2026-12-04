from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from . import ADAPTER_CODE_PATTERN, CITY_KATOTTG_PATTERN, PointType


class PickupPointQuery(BaseModel):
    city_katottg: str = Field(pattern=CITY_KATOTTG_PATTERN)
    carrier_code: str | None = Field(default=None, pattern=ADAPTER_CODE_PATTERN)
    point_type: PointType | None = None
    q: (
        Annotated[
            str,
            StringConstraints(
                strip_whitespace=True, max_length=100, pattern=r"^[^\x00]+$"
            ),
        ]
        | None
    ) = None
    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=2**63 - 1)


class PickupPointItem(BaseModel):
    id: UUID
    carrier_code: str
    point_type: PointType
    number: str | None
    address: str | None
    latitude: float | None
    longitude: float | None


class PickupPointPage(BaseModel):
    items: list[PickupPointItem]
    next_offset: int | None
