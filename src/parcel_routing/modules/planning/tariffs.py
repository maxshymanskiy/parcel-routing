from collections.abc import Mapping
from functools import cache
from importlib.resources import files
from typing import Literal

from pydantic import BaseModel, ConfigDict, NonNegativeInt, PositiveInt

from parcel_routing.modules.catalog.schemas import Point

from .schemas import Assignment, IssueCode, ParcelInput, PlanningIssue

_DIMENSIONS = ("length_mm", "width_mm", "height_mm")


class Band(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    category: str
    max_weight_g: PositiveInt
    max_volume_mm3: PositiveInt | None = None
    price_kop: NonNegativeInt | None
    days: NonNegativeInt | None = None


class Service(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str
    point_types: tuple[str, ...]
    bands: tuple[Band, ...]


class TariffCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str
    currency: Literal["UAH"]
    handover_costs: dict[str, NonNegativeInt]
    carriers: dict[str, tuple[Service, ...]]


@cache
def demo_tariffs() -> TariffCatalog:
    return TariffCatalog.model_validate_json(
        files(__package__).joinpath("demo-tariffs.json").read_text(encoding="utf-8")
    )


def quote_parcel(
    point: Point,
    parcel: ParcelInput,
    tariffs: TariffCatalog,
    handover_costs: Mapping[str, int],
) -> tuple[tuple[Assignment, ...], tuple[PlanningIssue, ...]]:
    def issue(code: IssueCode, fields: tuple[str, ...] = ()) -> PlanningIssue:
        return PlanningIssue(
            code=code,
            parcel_id=parcel.id,
            point_id=point.id,
            carrier_code=point.carrier_code,
            fields=fields,
        )

    if not point.active:
        return (), (issue("POINT_INACTIVE"),)
    if parcel.weight_g is None:
        return (), (issue("MISSING_MEASUREMENTS", ("weight_g",)),)

    limits = {
        "weight_g": point.max_weight_g,
        "length_mm": point.max_length_mm,
        "width_mm": point.max_width_mm,
        "height_mm": point.max_height_mm,
    }
    measurements = {field: getattr(parcel, field) for field in limits}
    exceeded = tuple(
        field
        for field, limit in limits.items()
        if limit is not None
        and (value := measurements[field]) is not None
        and value > limit
    )
    if exceeded:
        return (), (issue("POINT_LIMIT_EXCEEDED", exceeded),)
    unchecked_dimensions = tuple(
        field
        for field in _DIMENSIONS
        if limits[field] is not None and measurements[field] is None
    )
    if unchecked_dimensions:
        return (), (issue("MISSING_MEASUREMENTS", unchecked_dimensions),)
    unknown_is_unbounded = (
        point.carrier_code == "ukrposhta" and point.point_type == "branch"
    )
    if point.max_weight_g is None and not unknown_is_unbounded:
        return (), (issue("UNKNOWN_POINT_LIMIT", ("weight_g",)),)

    if point.carrier_code not in tariffs.carriers:
        return (), (issue("NO_TARIFF_DATA"),)
    services = tuple(
        service
        for service in tariffs.carriers[point.carrier_code]
        if point.point_type in service.point_types
    )
    if not services:
        return (), (issue("NO_SERVICE"),)
    if point.carrier_code not in handover_costs:
        return (), (issue("NO_HANDOVER_FEE"),)

    missing_dimensions = tuple(
        field for field in _DIMENSIONS if measurements[field] is None
    )
    volume = None
    if (
        parcel.length_mm is not None
        and parcel.width_mm is not None
        and parcel.height_mm is not None
    ):
        volume = parcel.length_mm * parcel.width_mm * parcel.height_mm
    unknown_dimensions = tuple(field for field in _DIMENSIONS if limits[field] is None)
    options = []
    issues = []
    for service in services:
        for band in service.bands:
            if parcel.weight_g > band.max_weight_g:
                continue
            if band.max_volume_mm3 is not None:
                if volume is None:
                    issues.append(issue("MISSING_MEASUREMENTS", missing_dimensions))
                    break
                if volume > band.max_volume_mm3:
                    continue
                if unknown_dimensions and not unknown_is_unbounded:
                    issues.append(issue("UNKNOWN_POINT_LIMIT", unknown_dimensions))
                    break
            if band.price_kop is None:
                issues.append(issue("NO_TARIFF_PRICE"))
                break
            options.append(
                Assignment(
                    parcel_id=parcel.id,
                    number=parcel.number,
                    point_id=point.id,
                    point_address=point.address,
                    distance_m=round(point.distance_m)
                    if point.distance_m is not None
                    else None,
                    carrier_code=point.carrier_code,
                    service_code=service.code,
                    category=band.category,
                    price_kop=band.price_kop,
                    days=band.days,
                    **measurements,
                )
            )
            break
        else:
            issues.append(issue("NO_TARIFF_CATEGORY"))
    return tuple(options), tuple(dict.fromkeys(issues))
