"""Validated snapshot records handed from the parser to the store."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from parcel_routing.modules.catalog.imports import ImportedPoint


class SnapshotError(ValueError):
    """The snapshot cannot be imported into the catalog."""


@dataclass(frozen=True, slots=True)
class CarrierSnapshot:
    adapter_code: str
    company_id: UUID
    points: tuple[ImportedPoint, ...]


@dataclass(frozen=True, slots=True)
class Snapshot:
    captured_at: datetime
    city_katottg: str
    carriers: tuple[CarrierSnapshot, ...]
