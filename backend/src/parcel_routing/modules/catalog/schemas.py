"""Pickup-point API schemas and the plain records other modules read."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Annotated, Protocol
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


@dataclass(frozen=True, slots=True)
class Point:
    """A candidate pickup point; a limit of ``None`` means the carrier sets none."""

    id: UUID
    carrier_code: str
    point_type: str
    address: str | None = None
    active: bool = True
    distance_m: float | None = None
    max_weight_g: int | None = None
    max_length_mm: int | None = None
    max_width_mm: int | None = None
    max_height_mm: int | None = None


@dataclass(frozen=True, slots=True)
class PointDetails:
    id: UUID
    external_id: str
    point_type: str
    address: str | None
    active: bool
    carrier_code: str
    latitude: float | None = None
    longitude: float | None = None


class ParcelMeasurements(Protocol):
    @property
    def weight_g(self) -> int | None: ...

    @property
    def length_mm(self) -> int | None: ...

    @property
    def width_mm(self) -> int | None: ...

    @property
    def height_mm(self) -> int | None: ...


@dataclass(frozen=True, slots=True)
class PointSearch:
    """What to load for one order.

    The points in ``requested_ids`` and ``origin_id`` are always returned. With
    ``nearby_for`` and ``radius_m``, active points within the radius that fit at least
    one of the given parcels are added.
    """

    origin_id: UUID
    requested_ids: Collection[UUID]
    nearby_for: Sequence[ParcelMeasurements] = ()
    radius_m: int | None = None
