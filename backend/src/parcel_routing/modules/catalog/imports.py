from dataclasses import dataclass

from . import PointType


@dataclass(frozen=True, slots=True)
class ImportedPoint:
    external_id: str
    point_type: PointType
    number: str | None
    address: str | None
    active: bool
    coordinates: tuple[float, float] | None  # Longitude, latitude in EPSG:4326.
    max_weight_g: int | None
