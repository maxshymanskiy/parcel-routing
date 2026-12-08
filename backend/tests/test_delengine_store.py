from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from geoalchemy2 import Geometry
from sqlalchemy import cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.delengine.snapshot import (
    CarrierSnapshot,
    Snapshot,
    SnapshotError,
)
from parcel_routing.delengine.store import import_snapshot
from parcel_routing.models import Carrier, PickupPoint
from parcel_routing.modules.catalog.imports import ImportedPoint
from parcel_routing.modules.catalog.repository import POINT_BATCH_SIZE

pytestmark = pytest.mark.anyio
CAPTURED_AT = datetime(2026, 12, 3, 21, 1, tzinfo=UTC)
CITY_KATOTTG = "UA00000000000000001"


def _point(external_id: str) -> ImportedPoint:
    return ImportedPoint(
        external_id, "branch", "001", "Fixture address", True, None, 5000
    )


def _carrier(*points: ImportedPoint) -> CarrierSnapshot:
    return CarrierSnapshot(f"fixture-{uuid4()}", uuid4(), points)


def _snapshot(*carriers: CarrierSnapshot) -> Snapshot:
    return Snapshot(CAPTURED_AT, CITY_KATOTTG, carriers)


async def test_only_newer_point_snapshot_updates_source_fields(
    session: AsyncSession,
) -> None:
    original = replace(_point("test-04-007"), coordinates=(10.0, 20.0))
    omitted = _point("test-04-008")
    carrier = _carrier(original, omitted)
    first_snapshot = _snapshot(carrier)
    assert await import_snapshot(session, first_snapshot) == 2
    assert await import_snapshot(session, first_snapshot) == 0

    points = await session.scalars(
        select(PickupPoint)
        .join(Carrier)
        .where(Carrier.adapter_code == carrier.adapter_code)
        .order_by(PickupPoint.external_id)
    )
    point, omitted_point = points.all()
    point_id = point.id
    point.max_length_mm = 400
    await session.flush()
    geometry = cast(PickupPoint.location, Geometry())
    coords = await session.execute(
        select(func.ST_X(geometry), func.ST_Y(geometry), func.ST_SRID(geometry)).where(
            PickupPoint.id == point_id
        )
    )
    assert tuple(coords.one()) == (10.0, 20.0, 4326)

    updated = replace(
        original,
        point_type="locker",
        number="002",
        address=None,
        active=False,
        coordinates=None,
        max_weight_g=None,
    )
    changed_carrier = replace(carrier, points=(updated,))
    assert await import_snapshot(session, _snapshot(changed_carrier)) == 0
    await session.refresh(point)
    assert point.active is True

    newer = replace(
        _snapshot(changed_carrier),
        captured_at=CAPTURED_AT + timedelta(days=1),
        city_katottg="UA00000000000000002",
    )
    assert await import_snapshot(session, newer) == 1
    assert await import_snapshot(session, first_snapshot) == 0

    await session.refresh(point)
    await session.refresh(omitted_point)
    assert point.id == point_id
    assert point.snapshot_at == newer.captured_at
    assert point.city_katottg == newer.city_katottg
    assert point.point_type == "locker"
    assert point.number == "002"
    assert point.address is None
    assert point.active is False
    assert point.location is None
    assert point.max_weight_g is None
    assert point.max_length_mm == 400
    assert omitted_point.active is True
    assert omitted_point.snapshot_at == first_snapshot.captured_at


async def test_same_external_id_is_independent_across_carriers_and_sources(
    session: AsyncSession,
) -> None:
    point = _point("fixture-shared-id")
    first = _carrier(point)
    second = _carrier(replace(point, address="Other carrier"))
    assert await import_snapshot(session, _snapshot(first, second)) == 2
    carrier_id = await session.scalar(
        select(Carrier.id).where(Carrier.adapter_code == first.adapter_code)
    )
    session.add(
        PickupPoint(
            carrier_id=carrier_id,
            source="other-source",
            external_id=point.external_id,
            city_katottg=CITY_KATOTTG,
            point_type=point.point_type,
            address="Other source",
            active=True,
            snapshot_at=CAPTURED_AT,
        )
    )
    await session.flush()

    first = replace(first, points=(replace(point, address="Updated first carrier"),))
    newer = replace(_snapshot(first), captured_at=CAPTURED_AT + timedelta(days=1))
    assert await import_snapshot(session, newer) == 1
    rows = await session.execute(
        select(Carrier.adapter_code, PickupPoint.source, PickupPoint.address)
        .join(PickupPoint)
        .where(Carrier.adapter_code.in_((first.adapter_code, second.adapter_code)))
    )
    assert set(rows.all()) == {
        (first.adapter_code, "delengine", "Updated first carrier"),
        (first.adapter_code, "other-source", "Other source"),
        (second.adapter_code, "delengine", "Other carrier"),
    }


@pytest.mark.parametrize("conflicting_field", ["adapter_code", "company_id"])
async def test_carrier_mapping_conflict_allows_rollback_of_the_whole_snapshot(
    session: AsyncSession, conflicting_field: str
) -> None:
    existing = CarrierSnapshot(f"z-fixture-{uuid4()}", uuid4(), (_point("existing"),))
    assert await import_snapshot(session, _snapshot(existing)) == 1
    existing_id = await session.scalar(
        select(Carrier.id).where(Carrier.adapter_code == existing.adapter_code)
    )
    first = CarrierSnapshot(f"a-fixture-{uuid4()}", uuid4(), (_point("first"),))
    conflicting = CarrierSnapshot(
        f"zz-fixture-{uuid4()}", uuid4(), (_point("conflict"),)
    )
    conflicting = replace(
        conflicting, **{conflicting_field: getattr(existing, conflicting_field)}
    )

    with pytest.raises(SnapshotError, match="Conflicting DelEngine company mapping"):
        async with session.begin_nested():
            await import_snapshot(session, _snapshot(conflicting, first))

    mappings = await session.execute(
        select(Carrier.id, Carrier.adapter_code, Carrier.delengine_company_id).where(
            Carrier.adapter_code.in_(
                (existing.adapter_code, first.adapter_code, conflicting.adapter_code)
            )
        )
    )
    assert [tuple(row) for row in mappings] == [
        (existing_id, existing.adapter_code, existing.company_id)
    ]


async def test_import_counts_points_across_batches(session: AsyncSession) -> None:
    points = tuple(
        _point(f"fixture-point-{number}") for number in range(POINT_BATCH_SIZE + 1)
    )
    snapshot = _snapshot(_carrier(*points))

    assert await import_snapshot(session, snapshot) == len(points)
    assert await import_snapshot(session, snapshot) == 0


async def test_import_links_existing_carrier_without_replacing_demo_points(
    session: AsyncSession,
) -> None:
    carrier = Carrier(adapter_code=f"existing-{uuid4()}")
    session.add(carrier)
    await session.flush()
    existing = PickupPoint(
        carrier_id=carrier.id,
        source="synthetic-demo",
        external_id="fixture",
        city_katottg="UA56060470010041018",
        active=True,
        point_type="branch",
        snapshot_at=datetime.now(UTC),
    )
    session.add(existing)
    await session.flush()
    expected_carrier_id = carrier.id
    expected_point_id = existing.id
    company_id = uuid4()
    snapshot = _snapshot(
        CarrierSnapshot(carrier.adapter_code, company_id, (_point("fixture"),))
    )

    assert await import_snapshot(session, snapshot) == 1
    assert await import_snapshot(session, snapshot) == 0
    await session.refresh(carrier)
    assert carrier.id == expected_carrier_id
    assert carrier.delengine_company_id == company_id
    points = (
        await session.scalars(
            select(PickupPoint).where(PickupPoint.carrier_id == carrier.id)
        )
    ).all()
    assert {point.source for point in points} == {"synthetic-demo", "delengine"}
    assert (
        next(point.id for point in points if point.source == "synthetic-demo")
        == expected_point_id
    )
