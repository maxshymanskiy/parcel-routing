from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from geoalchemy2.elements import WKTElement
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.models import Carrier, PickupPoint

pytestmark = pytest.mark.anyio
SNAPSHOT_AT = datetime(2026, 1, 9, 12, tzinfo=UTC)


def pickup_point(carrier_id: UUID, **fields: object) -> PickupPoint:
    values = {
        "carrier_id": carrier_id,
        "source": "fixture",
        "external_id": "point-04-007",
        "city_katottg": "UA00000000000000000",
        "point_type": "branch",
        "active": True,
        "snapshot_at": SNAPSHOT_AT,
    }
    return PickupPoint(**(values | fields))


@pytest.fixture
async def carrier(session: AsyncSession) -> Carrier:
    carrier = Carrier(adapter_code=f"fixture-{uuid4()}", delengine_company_id=uuid4())
    session.add(carrier)
    await session.flush()
    return carrier


@pytest.mark.parametrize("field", ["adapter_code", "delengine_company_id"])
async def test_carrier_identifiers_are_unique(
    session: AsyncSession, carrier: Carrier, field: str
) -> None:
    duplicate = Carrier(adapter_code=f"fixture-{uuid4()}", delengine_company_id=uuid4())
    setattr(duplicate, field, getattr(carrier, field))

    with pytest.raises(IntegrityError) as error:
        async with session.begin_nested():
            session.add(duplicate)
            await session.flush()

    assert error.value.orig.diag.constraint_name == f"uq_carrier_{field}"


async def test_external_point_id_is_unique_per_source_and_carrier_f04(
    session: AsyncSession, carrier: Carrier
) -> None:
    other_carrier = Carrier(
        adapter_code=f"fixture-{uuid4()}", delengine_company_id=uuid4()
    )
    session.add(other_carrier)
    await session.flush()

    point = pickup_point(carrier.id, address="Test address")
    same_address = pickup_point(
        carrier.id, external_id="point-04-008", address=point.address
    )
    other_source = pickup_point(
        carrier.id, source="fixture-archive", address=point.address
    )
    other_point = pickup_point(other_carrier.id, address=point.address)
    session.add_all([point, same_address, other_source, other_point])
    await session.flush()

    with pytest.raises(IntegrityError) as error:
        async with session.begin_nested():
            session.add(pickup_point(carrier.id))
            await session.flush()

    assert point.external_id == "point-04-007"
    assert error.value.orig.diag.constraint_name == "uq_pickup_point_source_id"


async def test_missing_catalog_fields_remain_null(
    session: AsyncSession, carrier: Carrier
) -> None:
    point = pickup_point(carrier.id, active=False)
    weighed_point = pickup_point(
        carrier.id, external_id="point-04-008", max_weight_g=1500
    )
    session.add_all([point, weighed_point])
    await session.flush()
    await session.refresh(point)
    await session.refresh(weighed_point)

    assert point.number is None
    assert point.address is None
    assert point.location is None
    assert point.max_weight_g is None
    assert point.max_length_mm is None
    assert point.max_width_mm is None
    assert point.max_height_mm is None
    assert point.active is False
    assert point.snapshot_at == SNAPSHOT_AT
    assert weighed_point.max_weight_g == 1500


async def test_pickup_point_requires_an_existing_carrier(session: AsyncSession) -> None:
    with pytest.raises(IntegrityError) as error:
        async with session.begin_nested():
            session.add(pickup_point(uuid4()))
            await session.flush()

    assert error.value.orig.diag.constraint_name == "pickup_point_carrier_id_fkey"


@pytest.mark.parametrize(
    ("field", "constraint"),
    [
        ("max_weight_g", "ck_pickup_point_positive_weight"),
        ("max_length_mm", "ck_pickup_point_positive_length"),
        ("max_width_mm", "ck_pickup_point_positive_width"),
        ("max_height_mm", "ck_pickup_point_positive_height"),
    ],
)
async def test_a_known_catalog_limit_must_be_positive(
    session: AsyncSession, carrier: Carrier, field: str, constraint: str
) -> None:
    with pytest.raises(IntegrityError) as error:
        async with session.begin_nested():
            session.add(pickup_point(carrier.id, **{field: 0}))
            await session.flush()

    assert error.value.orig.diag.constraint_name == constraint


async def test_location_is_a_wgs84_point_with_meter_distances_f11(
    session: AsyncSession, carrier: Carrier
) -> None:
    point = pickup_point(carrier.id, location=WKTElement("POINT(10 20)", srid=4326))
    session.add(point)
    await session.flush()

    nearby = func.ST_GeogFromText("SRID=4326;POINT(10.001 20)")
    result = await session.execute(
        select(
            PickupPoint.location,
            func.ST_Distance(PickupPoint.location, nearby),
            func.ST_DWithin(PickupPoint.location, nearby, 110),
            func.ST_DWithin(PickupPoint.location, nearby, 100),
        ).where(PickupPoint.id == point.id)
    )
    location, distance_m, within_110_m, within_100_m = result.one()
    assert location.srid == 4326
    assert distance_m == pytest.approx(104.65, abs=0.1)
    assert within_110_m is True
    assert within_100_m is False


async def test_pickup_point_has_exactly_one_gist_location_index(
    session: AsyncSession,
) -> None:
    result = await session.execute(
        text("""
            SELECT indexname, indexdef
            FROM pg_indexes
            WHERE schemaname = current_schema()
              AND tablename = 'pickup_point'
              AND indexdef LIKE '%USING gist%'
        """)
    )
    name, definition = result.one()
    assert name == "ix_pickup_point_location_gist"
    assert "USING gist (location)" in definition
