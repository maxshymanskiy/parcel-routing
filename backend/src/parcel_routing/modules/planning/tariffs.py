"""Tariff data and the price a carrier asks for one parcel at one pickup point.

A :class:`TariffCatalog` lists, for every carrier, services with weight bands (and optional
volume bands). A band price is what the carrier charges for a single parcel; the catalog
also holds the per-carrier handover fee that the store pays once per carrier per batch.
:func:`quote_parcel` turns a parcel and a point from the catalog into priced assignments,
or into issues that say why none could be made. The module is pure: it reads no database and
changes no input.
"""

from collections.abc import Mapping
from functools import cache
from importlib.resources import files
from typing import Literal

from pydantic import BaseModel, ConfigDict, NonNegativeInt, PositiveInt

from parcel_routing.modules.catalog.schemas import Point

from .schemas import Assignment, IssueCode, ParcelInput, PlanningIssue

_DIMENSIONS = ("length_mm", "width_mm", "height_mm")


class Band(BaseModel):
    """One price step of a service: parcels up to a weight (and volume) cost ``price_kop``.

    ``price_kop`` None means the band exists but its price is not known. ``days`` None
    means the transit time is not known. ``max_volume_mm3`` None means the band has no
    volume limit, so parcel dimensions are not needed for it.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    category: str
    max_weight_g: PositiveInt
    max_volume_mm3: PositiveInt | None = None
    price_kop: NonNegativeInt | None
    days: NonNegativeInt | None = None


class Service(BaseModel):
    """A carrier service: the point types it delivers to and its bands, lightest first."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str
    point_types: tuple[str, ...]
    bands: tuple[Band, ...]


class TariffCatalog(BaseModel):
    """Versioned tariffs: services per carrier code and the handover fee per carrier code."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str
    currency: Literal["UAH"]
    handover_costs: dict[str, NonNegativeInt]
    carriers: dict[str, tuple[Service, ...]]


@cache
def demo_tariffs() -> TariffCatalog:
    """The tariffs shipped in ``demo-tariffs.json``, loaded once."""
    return TariffCatalog.model_validate_json(
        files(__package__).joinpath("demo-tariffs.json").read_text(encoding="utf-8")
    )


def quote_parcel(
    point: Point,
    parcel: ParcelInput,
    tariffs: TariffCatalog,
    handover_costs: Mapping[str, int],
) -> tuple[tuple[Assignment, ...], tuple[PlanningIssue, ...]]:
    """Offer ``parcel`` at ``point``: one assignment per service that can carry it.

    Nothing is offered unless the parcel passes the point checks, in this order: the point
    is active; the parcel weight is known; no measured value exceeds a limit the point
    declares (weight, length, width, height); every dimension the point limits is
    measured; the point declares a weight limit (only a Ukrposhta branch may leave it
    unbounded); the carrier has tariffs, a service for the point type and a handover fee
    in ``handover_costs``. The first failing check returns no offers and one issue.

    Every service for the point type is then priced separately. Its bands are scanned in
    the order given, and the first one that fits wins, so bands must go from the lightest
    to the heaviest. A band fits when the parcel weight does not exceed its
    ``max_weight_g`` and, if the band has a volume limit, the parcel volume (length times
    width times height) does not exceed it. A volume-limited band needs all three parcel
    dimensions and, unless the point is an unbounded Ukrposhta branch, a declared limit
    for all three dimensions; otherwise the service stops with an issue instead of trying
    heavier bands. A fitting band without a price stops the service with
    ``NO_TARIFF_PRICE``; a service where no band fits yields ``NO_TARIFF_CATEGORY``.
    A service that stops with an issue offers nothing, other services are unaffected.

    The price is the band price for this one parcel. Handover fees are not part of an
    offer; they are charged per carrier later (see :mod:`.costs`). Issues are returned
    without duplicates, in order of first occurrence.
    """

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
