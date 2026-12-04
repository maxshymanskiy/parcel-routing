from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from parcel_routing.pickup_points import PointType


class SnapshotError(ValueError):
    """The snapshot cannot be imported into the catalog."""


@dataclass(frozen=True, slots=True)
class PointSnapshot:
    external_id: str
    point_type: PointType
    number: str | None
    address: str | None
    active: bool
    coordinates: tuple[float, float] | None  # Longitude, latitude in EPSG:4326.
    max_weight_g: int | None


@dataclass(frozen=True, slots=True)
class CarrierSnapshot:
    adapter_code: str
    company_id: UUID
    points: tuple[PointSnapshot, ...]


@dataclass(frozen=True, slots=True)
class Snapshot:
    captured_at: datetime
    city_katottg: str
    carriers: tuple[CarrierSnapshot, ...]
