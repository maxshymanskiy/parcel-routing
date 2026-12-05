import json
from copy import deepcopy
from datetime import datetime
from uuid import UUID

import pytest

from parcel_routing.delengine.parse import load_snapshot
from parcel_routing.delengine.snapshot import SnapshotError
from parcel_routing.modules.catalog.imports import ImportedPoint

COMPANY = "72d4aa96-1a0b-4553-b57f-6e25e00bdabb"
SETTLEMENT = "3f18daeb-8039-444f-aecc-ffd643f52169"
BRANCH = "f6af991d-0041-4a3a-8295-0a95543e40b2"
LOCKER = "3c558b94-0a62-454e-8f6a-13524c5c708e"
OTHER_ID = "56690b0d-d738-4f0c-aa3e-b9de5b9a4445"


def department(point_id="point/A1", **fields):
    return {
        "uuid": point_id,
        "company": {"uuid": COMPANY},
        "settlement": {"uuid": SETTLEMENT},
        "department_type": {"uuid": BRANCH},
        "status": "1",
        "number": "01-A",
        "address_uk": "вул. Соборна, 12",
        "latitude": "50.6199",
        "longitude": 26.2516,
        "weight_limit": 2.701,
        **fields,
    }


def page(current, total, per_page, *rows, status="success"):
    return {
        "status": status,
        "paginate": {"total": total, "per_page": per_page, "current_page": current},
        "data": list(rows),
    }


@pytest.fixture
def bundle():
    return {
        "schema_version": 1,
        "captured_at": "2026-12-03T21:01:11+02:00",
        "settlement_uuid": SETTLEMENT,
        "city_katottg": "UA56060430010061571",
        "carriers": [
            {
                "adapter_code": "test-carrier",
                "company_id": COMPANY,
                "department_types": {BRANCH: "branch", LOCKER: "locker"},
                "pages": [page(1, 1, 2, department())],
            }
        ],
    }


@pytest.fixture
def parse(tmp_path):
    def parse_bundle(value):
        path = tmp_path / "snapshot.json"
        path.write_text(json.dumps(value), encoding="utf-8")
        return load_snapshot(path)

    return parse_bundle


def test_snapshot_normalizes_all_pages(bundle, parse):
    bundle["carriers"][0]["pages"] = [
        page(1, 3, 2, department(), department("point/B2", status=2)),
        page(
            2,
            3,
            2,
            department(
                "point/C3",
                department_type={"uuid": LOCKER},
                number=8,
                address_uk=None,
                status=1,
                latitude=" ",
                weight_limit="0",
            ),
            status="trial",
        ),
    ]

    snapshot = parse(bundle)
    (carrier,) = snapshot.carriers

    assert snapshot.captured_at == datetime.fromisoformat(bundle["captured_at"])
    assert snapshot.city_katottg == bundle["city_katottg"]
    assert carrier.company_id == UUID(COMPANY)
    assert carrier.adapter_code == "test-carrier"
    assert carrier.points[0] == ImportedPoint(
        external_id="point/A1",
        point_type="branch",
        number="01-A",
        address="вул. Соборна, 12",
        active=True,
        coordinates=(26.2516, 50.6199),
        max_weight_g=2701,
    )
    assert carrier.points[1].active is False
    assert carrier.points[2] == ImportedPoint(
        external_id="point/C3",
        point_type="locker",
        number="8",
        address=None,
        active=True,
        coordinates=None,
        max_weight_g=None,
    )


def test_empty_result_requires_page_one(bundle, parse):
    carrier = bundle["carriers"][0]
    carrier["department_types"] = {}
    carrier["pages"] = [page(1, 0, 2)]
    assert parse(bundle).carriers[0].points == ()

    carrier["pages"] = [page(2, 0, 2)]
    with pytest.raises(SnapshotError, match=r"current_page: duplicate or out-of-range"):
        parse(bundle)


@pytest.mark.parametrize(
    ("pages", "reason"),
    [
        ([], r"pages: expected a nonempty array"),
        ([page(1, 2, 1, department())], r"pages: missing"),
        ([page(1, 3, 2, department())], r"data: expected an array of 2 rows"),
        (
            [page(1, 2, 1, department()), page(1, 2, 1, department("later"))],
            r"current_page: duplicate",
        ),
        (
            [page(1, 2, 1, department()), page(2, 2, 1, department())],
            r"data\[0\].uuid: duplicate point ID",
        ),
        (
            [page(1, 2, 1, department()), page(2, 3, 1, department("later"))],
            r"paginate: total or page size changed",
        ),
        (
            [page(1, 2, 1, department()), page(2, 2, 2, department("later"))],
            r"paginate: total or page size changed",
        ),
        ([page(1, 0, 1, status="error")], r"status: expected success or trial"),
        ([page(1, True, 1)], r"total: expected an integer"),
        ([page(1, 0, 0)], r"per_page: expected an integer"),
    ],
)
def test_rejects_incomplete_or_inconsistent_pagination(bundle, parse, pages, reason):
    bundle["carriers"][0]["pages"] = pages

    with pytest.raises(SnapshotError, match=reason):
        parse(bundle)


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("uuid", " \t", r"uuid: expected a nonblank point ID"),
        ("uuid", 42, r"uuid: expected a string"),
        ("company", {"uuid": OTHER_ID}, r"company.uuid: does not match"),
        ("settlement", {"uuid": OTHER_ID}, r"settlement.uuid: does not match"),
        ("department_type", {"uuid": OTHER_ID}, r"department_type.uuid: unmapped"),
        ("status", True, r"status: expected a provider status"),
        ("status", "5", r"status: expected a provider status"),
        ("latitude", "91", r"latitude: must be between"),
        ("longitude", -181, r"longitude: must be between"),
        ("longitude", float("inf"), r"longitude: expected a finite number"),
        ("latitude", "private-value", r"latitude: expected a finite number"),
        ("weight_limit", "NaN", r"weight_limit: expected a finite number"),
        ("weight_limit", "-1", r"weight_limit: weight is outside"),
        ("weight_limit", "2147483.648", r"weight_limit: weight is outside"),
        (
            "weight_limit",
            "2.70100000000000000000000000000001",
            r"weight_limit: weight must be an exact number of grams",
        ),
        ("address_uk", 42, r"address_uk: expected a string"),
    ],
)
def test_rejects_invalid_department_values(bundle, parse, field, value, reason):
    bundle["carriers"][0]["pages"][0]["data"][0][field] = value

    location = r"carriers\[0\]\.pages\[0\]\.data\[0\]"
    with pytest.raises(SnapshotError, match=rf"{location}\.{reason}") as error:
        parse(bundle)

    assert "private-value" not in str(error.value)


def test_preserves_optional_fields_and_exact_postgres_weight_limit(bundle, parse):
    row = bundle["carriers"][0]["pages"][0]["data"][0]
    row.pop("latitude")
    row.pop("number")
    row.pop("address_uk")
    row["weight_limit"] = "2147483.647"

    point = parse(bundle).carriers[0].points[0]

    assert point.number is None
    assert point.address is None
    assert point.coordinates is None
    assert point.max_weight_g == 2_147_483_647


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("schema_version", True, "schema_version: expected version 1"),
        ("captured_at", "2026-12-03T21:01:11", "captured_at: expected"),
        ("city_katottg", "UA5606043001006157", "city_katottg: expected"),
        ("settlement_uuid", "unparseable", "settlement_uuid: expected a UUID"),
        ("carriers", [], "carriers: expected a nonempty array"),
        ("extra", "private-value", "snapshot: unexpected or missing bundle fields"),
    ],
)
def test_rejects_invalid_bundle_fields(bundle, parse, field, value, reason):
    bundle[field] = value

    with pytest.raises(SnapshotError, match=reason):
        parse(bundle)


def test_rejects_duplicate_carriers(bundle, parse):
    carrier = deepcopy(bundle["carriers"][0])
    bundle["carriers"].append(carrier)
    with pytest.raises(SnapshotError, match="adapter_code: duplicate carrier code"):
        parse(bundle)

    carrier["adapter_code"] = "another-carrier"
    with pytest.raises(SnapshotError, match="company_id: duplicate carrier company"):
        parse(bundle)


def test_read_errors_keep_file_and_contents_private(tmp_path):
    path = tmp_path / "private-file.json"
    with pytest.raises(
        SnapshotError, match="^snapshot: could not read the input file$"
    ):
        load_snapshot(path)

    path.write_text('{"private-field": "private-value"', encoding="utf-8")
    with pytest.raises(SnapshotError, match="^snapshot: expected a UTF-8 JSON file$"):
        load_snapshot(path)
