"""Reading and checking a DelEngine snapshot file.

The bundle is validated completely before anything is imported: field sets,
pagination, point references and weight units. Any problem raises
:class:`~tools.delengine.snapshot.SnapshotError` naming the offending location.
"""

import json
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import UUID

from parcel_routing.modules.catalog import (
    ADAPTER_CODE_PATTERN,
    CITY_KATOTTG_PATTERN,
    PointType,
)
from parcel_routing.modules.catalog.imports import ImportedPoint

from .snapshot import CarrierSnapshot, Snapshot, SnapshotError

_BUNDLE_KEYS = {
    "schema_version",
    "captured_at",
    "city_katottg",
    "settlement_uuid",
    "carriers",
}
_CARRIER_KEYS = {"adapter_code", "company_id", "department_types", "pages"}
_ADAPTER_CODE = re.compile(ADAPTER_CODE_PATTERN)
_KATOTTG = re.compile(CITY_KATOTTG_PATTERN)
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_GRAM_IN_KG = Decimal("0.001")
_MAX_WEIGHT_KG = Decimal("2147483.647")  # Catalog weight is a PostgreSQL integer.


def _object(value: object, location: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise SnapshotError(f"{location}: expected an object")
    return value


def _nonempty_list(value: object, location: str) -> list[object]:
    if not isinstance(value, list) or not value:
        raise SnapshotError(f"{location}: expected a nonempty array")
    return value


def _uuid(value: object, location: str) -> UUID:
    if isinstance(value, str):
        try:
            return UUID(value)
        except ValueError:
            pass
    raise SnapshotError(f"{location}: expected a UUID string")


def _captured_at(value: object) -> datetime:
    if isinstance(value, str):
        try:
            timestamp = datetime.fromisoformat(value)
        except ValueError:
            pass
        else:
            if timestamp.utcoffset() is not None:
                return timestamp
    raise SnapshotError("captured_at: expected an ISO-8601 datetime with an offset")


def _integer(value: object, minimum: int, location: str) -> int:
    if type(value) is not int or value < minimum:
        raise SnapshotError(f"{location}: expected an integer of at least {minimum}")
    return value


def _missing(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _text(value: object, location: str) -> str:
    if not isinstance(value, str):
        raise SnapshotError(f"{location}: expected a string")
    if "\0" in value:
        raise SnapshotError(f"{location}: text contains a null character")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise SnapshotError(f"{location}: expected valid Unicode text") from None
    return value


def _decimal(value: object, location: str) -> Decimal:
    try:
        if type(value) is int or isinstance(value, Decimal):
            number = Decimal(value)
        elif isinstance(value, str) and _NUMBER.fullmatch(value.strip()):
            number = Decimal(value.strip())
        else:
            raise SnapshotError(f"{location}: expected a finite number")
    except InvalidOperation:
        raise SnapshotError(f"{location}: expected a finite number") from None
    if not number.is_finite():
        raise SnapshotError(f"{location}: expected a finite number")
    return number


def _coordinates(
    latitude: object, longitude: object, location: str
) -> tuple[float, float] | None:
    if _missing(latitude) or _missing(longitude):
        return None
    lat = _decimal(latitude, f"{location}.latitude")
    lon = _decimal(longitude, f"{location}.longitude")
    if not -90 <= lat <= 90:
        raise SnapshotError(f"{location}.latitude: must be between -90 and 90")
    if not -180 <= lon <= 180:
        raise SnapshotError(f"{location}.longitude: must be between -180 and 180")
    return float(lon), float(lat)


def _weight_grams(value: object, location: str) -> int | None:
    """Convert a weight limit in kilograms to grams; zero or blank means no limit."""
    if _missing(value):
        return None
    kilograms = _decimal(value, location)
    if kilograms == 0:
        return None
    if not 0 < kilograms <= _MAX_WEIGHT_KG:
        raise SnapshotError(f"{location}: weight is outside the supported range")
    rounded_kg = kilograms.quantize(_GRAM_IN_KG)
    if kilograms != rounded_kg:
        raise SnapshotError(f"{location}: weight must be an exact number of grams")
    return int(rounded_kg * 1_000)


def _department_types(value: object, location: str) -> dict[UUID, PointType]:
    mapping = {}
    for index, (key, kind) in enumerate(_object(value, location).items()):
        entry = f"{location}[{index}]"
        type_id = _uuid(key, entry)
        if kind not in ("branch", "locker"):
            raise SnapshotError(f"{entry}: expected branch or locker")
        if type_id in mapping:
            raise SnapshotError(f"{entry}: duplicate department type UUID")
        mapping[type_id] = kind
    return mapping


def _nested_uuid(row: dict[str, object], key: str, location: str) -> UUID:
    child = _object(row.get(key), f"{location}.{key}")
    return _uuid(child.get("uuid"), f"{location}.{key}.uuid")


def _point(
    value: object,
    company_id: UUID,
    settlement_id: UUID,
    types: dict[UUID, PointType],
    location: str,
) -> ImportedPoint:
    row = _object(value, location)
    point_id = _text(row.get("uuid"), f"{location}.uuid")
    if not point_id.strip():
        raise SnapshotError(f"{location}.uuid: expected a nonblank point ID")
    if _nested_uuid(row, "company", location) != company_id:
        raise SnapshotError(f"{location}.company.uuid: does not match the carrier")
    if _nested_uuid(row, "settlement", location) != settlement_id:
        raise SnapshotError(
            f"{location}.settlement.uuid: does not match the settlement"
        )
    point_type = types.get(_nested_uuid(row, "department_type", location))
    if point_type is None:
        raise SnapshotError(
            f"{location}.department_type.uuid: unmapped department type"
        )

    status = row.get("status")
    if type(status) is int:
        valid_status = 0 <= status <= 4
    else:
        valid_status = isinstance(status, str) and status in ("0", "1", "2", "3", "4")
    if not valid_status:
        raise SnapshotError(
            f"{location}.status: expected a provider status from 0 to 4"
        )

    raw_number = row.get("number")
    if type(raw_number) is int:
        number = str(raw_number)
    else:
        number = None if raw_number is None else _text(raw_number, f"{location}.number")
    address = row.get("address_uk")
    return ImportedPoint(
        external_id=point_id,
        point_type=point_type,
        number=number,
        address=None if address is None else _text(address, f"{location}.address_uk"),
        active=status in (1, "1"),
        coordinates=_coordinates(row.get("latitude"), row.get("longitude"), location),
        max_weight_g=_weight_grams(row.get("weight_limit"), f"{location}.weight_limit"),
    )


def _carrier(
    value: object,
    settlement_id: UUID,
    location: str,
) -> CarrierSnapshot:
    """Check one carrier's pages and collect its points.

    The pages must agree on total and page size, be numbered without gaps or
    repeats, and hold exactly the rows their number implies. A point ID may appear
    only once per carrier.
    """
    carrier = _object(value, location)
    if carrier.keys() != _CARRIER_KEYS:
        raise SnapshotError(f"{location}: unexpected or missing carrier fields")
    code = carrier["adapter_code"]
    if not isinstance(code, str) or not _ADAPTER_CODE.fullmatch(code):
        raise SnapshotError(f"{location}.adapter_code: expected a lowercase slug")
    company_id = _uuid(carrier["company_id"], f"{location}.company_id")
    types = _department_types(
        carrier["department_types"], f"{location}.department_types"
    )
    pages = _nonempty_list(carrier["pages"], f"{location}.pages")

    pagination = None
    seen_pages: set[int] = set()
    seen_points: set[str] = set()
    points: list[ImportedPoint] = []
    for index, value in enumerate(pages):
        page_location = f"{location}.pages[{index}]"
        page = _object(value, page_location)
        if page.get("status") not in ("success", "trial"):
            raise SnapshotError(f"{page_location}.status: expected success or trial")
        page_meta = _object(page.get("paginate"), f"{page_location}.paginate")
        total = _integer(page_meta.get("total"), 0, f"{page_location}.paginate.total")
        per_page = _integer(
            page_meta.get("per_page"), 1, f"{page_location}.paginate.per_page"
        )
        page_number = _integer(
            page_meta.get("current_page"), 1, f"{page_location}.paginate.current_page"
        )
        if pagination is not None and pagination != (total, per_page):
            raise SnapshotError(f"{page_location}.paginate: total or page size changed")
        pagination = (total, per_page)
        page_count = max(1, (total + per_page - 1) // per_page)
        if page_number > page_count or page_number in seen_pages:
            raise SnapshotError(
                f"{page_location}.paginate.current_page: duplicate or out-of-range page"
            )
        seen_pages.add(page_number)
        rows = page.get("data")
        expected = min(per_page, total - (page_number - 1) * per_page)
        if not isinstance(rows, list) or len(rows) != expected:
            raise SnapshotError(
                f"{page_location}.data: expected an array of {expected} rows"
            )
        for row_index, row in enumerate(rows):
            row_location = f"{page_location}.data[{row_index}]"
            point = _point(row, company_id, settlement_id, types, row_location)
            if point.external_id in seen_points:
                raise SnapshotError(f"{row_location}.uuid: duplicate point ID")
            seen_points.add(point.external_id)
            points.append(point)

    if len(seen_pages) != page_count:
        raise SnapshotError(f"{location}.pages: missing one or more pages")
    return CarrierSnapshot(
        adapter_code=code, company_id=company_id, points=tuple(points)
    )


def load_snapshot(path: Path) -> Snapshot:
    """Read and validate a complete DelEngine v1 snapshot before import."""
    try:
        with path.open(encoding="utf-8") as input_file:
            bundle = json.load(input_file, parse_float=Decimal, parse_constant=Decimal)
    except OSError:
        raise SnapshotError("snapshot: could not read the input file") from None
    except ValueError, InvalidOperation, RecursionError:
        raise SnapshotError("snapshot: expected a UTF-8 JSON file") from None

    document = _object(bundle, "snapshot")
    if document.keys() != _BUNDLE_KEYS:
        raise SnapshotError("snapshot: unexpected or missing bundle fields")
    if type(document["schema_version"]) is not int or document["schema_version"] != 1:
        raise SnapshotError("schema_version: expected version 1")
    captured_at = _captured_at(document["captured_at"])
    city = document["city_katottg"]
    if not isinstance(city, str) or not _KATOTTG.fullmatch(city):
        raise SnapshotError("city_katottg: expected UA followed by 17 digits")
    settlement_id = _uuid(document["settlement_uuid"], "settlement_uuid")
    carriers = []
    seen_codes: set[str] = set()
    seen_companies: set[UUID] = set()
    for index, value in enumerate(_nonempty_list(document["carriers"], "carriers")):
        location = f"carriers[{index}]"
        carrier = _carrier(value, settlement_id, location)
        if carrier.adapter_code in seen_codes:
            raise SnapshotError(f"{location}.adapter_code: duplicate carrier code")
        if carrier.company_id in seen_companies:
            raise SnapshotError(
                f"{location}.company_id: duplicate carrier company UUID"
            )
        seen_codes.add(carrier.adapter_code)
        seen_companies.add(carrier.company_id)
        carriers.append(carrier)
    return Snapshot(
        captured_at=captured_at, city_katottg=city, carriers=tuple(carriers)
    )
