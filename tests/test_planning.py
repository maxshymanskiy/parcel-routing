from datetime import UTC, datetime
from uuid import uuid4

import pytest
from geoalchemy2.elements import WKTElement
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.modules.catalog.models import Carrier, PickupPoint
from parcel_routing.modules.catalog.schemas import Point
from parcel_routing.modules.catalog.service import load_points
from parcel_routing.modules.planning.catalog_inputs import (
    calculate_catalog_plan as calculate_plan,
)
from parcel_routing.modules.planning.schemas import OrderInput, ParcelInput
from parcel_routing.modules.planning.tariffs import (
    Band,
    Service,
    TariffCatalog,
    demo_tariffs,
    quote_parcel,
)
from parcel_routing.shared.delivery import DeliveryPayer


def parcel(
    number: int, weight_g: int, sides: tuple[int, int, int] | None = None
) -> ParcelInput:
    dimensions = (
        dict(zip(("length_mm", "width_mm", "height_mm"), sides, strict=True))
        if sides
        else {}
    )
    return ParcelInput(id=uuid4(), number=number, weight_g=weight_g, **dimensions)


def test_demo_tariffs_use_weight_bands_and_physical_limits_f15() -> None:
    tariffs = demo_tariffs()
    nova = Point(uuid4(), "novaposhta", "branch", max_weight_g=5_000)
    meest = Point(uuid4(), "meest", "branch", max_weight_g=5_000)
    for weight in (2_700, 3_000):
        box = parcel(1, weight)
        a, _ = quote_parcel(nova, box, tariffs, tariffs.handover_costs)
        b, _ = quote_parcel(meest, box, tariffs, tariffs.handover_costs)
        assert (a[0].category, a[0].price_kop, a[0].weight_g) == (
            "До 3 кг",
            8_000,
            weight,
        )
        assert (b[0].category, b[0].price_kop) == ("До 5 кг", 9_000)
    higher, _ = quote_parcel(nova, parcel(1, 3_010), tariffs, tariffs.handover_costs)
    assert higher[0].category == "До 5 кг"
    low_limit = Point(uuid4(), "novaposhta", "branch", max_weight_g=3_000)
    rejected, issues = quote_parcel(
        low_limit, parcel(1, 3_500), tariffs, tariffs.handover_costs
    )
    assert not rejected and issues[0].code == "POINT_LIMIT_EXCEEDED"
    assert issues[0].fields == ("weight_g",)


def test_ukrposhta_branch_continues_with_unspecified_limits_f11_f15() -> None:
    tariffs = demo_tariffs()
    branch = Point(uuid4(), "ukrposhta", "branch")
    for sides, price in (((200, 200, 200), 8_000), ((300, 300, 300), 11_000)):
        quotes, issues = quote_parcel(
            branch, parcel(1, 2_700, sides), tariffs, tariffs.handover_costs
        )
        assert not issues
        assert (quotes[0].price_kop, quotes[0].weight_g) == (price, 2_700)
    missing_height = ParcelInput(
        id=uuid4(), number=1, weight_g=2_700, length_mm=200, width_mm=200
    )
    quotes, issues = quote_parcel(
        branch, missing_height, tariffs, tariffs.handover_costs
    )
    assert not quotes and issues[0].code == "MISSING_MEASUREMENTS"
    assert issues[0].fields == ("height_mm",)
    other = Point(uuid4(), "meest", "branch")
    quotes, issues = quote_parcel(
        other, missing_height, tariffs, tariffs.handover_costs
    )
    assert not quotes and issues[0].code == "UNKNOWN_POINT_LIMIT"


async def carrier(session: AsyncSession, code: str) -> Carrier:
    operator = Carrier(adapter_code=code, delengine_company_id=uuid4())
    session.add(operator)
    await session.flush()
    return operator


async def point(
    session: AsyncSession, operator: Carrier, offset: float | None, **overrides
) -> PickupPoint:
    fields = {
        "carrier_id": operator.id,
        "source": "planning-test",
        "external_id": str(uuid4()),
        "city_katottg": "UA00000000000000004",
        "point_type": "branch",
        "address": f"Test Point {operator.adapter_code} {offset}",
        "active": True,
        "snapshot_at": datetime(2026, 1, 1, tzinfo=UTC),
        "max_weight_g": 10_000,
        "location": WKTElement(f"POINT(26.25 {50.62 + offset})", srid=4326)
        if offset is not None
        else None,
    }
    pickup = PickupPoint(**(fields | overrides))
    session.add(pickup)
    await session.flush()
    return pickup


def working_order(
    initial: PickupPoint,
    parcels: tuple[ParcelInput, ...],
    payer: DeliveryPayer = DeliveryPayer.STORE,
    **overrides,
) -> OrderInput:
    fields = {
        "id": uuid4(),
        "external_order_id": "PLAN-1042",
        "initial_point_id": initial.id,
        "payer": payer,
        "allow_alternatives": True,
        "parcels": parcels,
    }
    return OrderInput(**(fields | overrides))


@pytest.mark.anyio
async def test_postgis_filters_limits_and_uses_nearest_priced_point_per_carrier_f11(
    session: AsyncSession,
) -> None:
    nova = await carrier(session, "novaposhta")
    meest = await carrier(session, "meest")
    branch_a = await point(session, nova, 0)
    irrelevant = await point(session, meest, 0.001, max_weight_g=2_000)
    no_tariff = await point(session, meest, 0.003, point_type="unsupported")
    branch_b = await point(session, meest, 0.0072)
    awaiting_fallback = await point(session, meest, 0.008)
    too_far = await point(session, meest, 0.012)
    inactive = await point(session, meest, 0.004, active=False)
    no_coords = await point(session, meest, None)
    boxes = (parcel(1, 2_700), parcel(2, 2_900))
    db_points = await load_points(
        session,
        origin_id=branch_a.id,
        requested_ids=set(),
        nearby_for=boxes,
        radius_m=1_000,
    )
    assert set(db_points) == {
        branch_a.id,
        no_tariff.id,
        branch_b.id,
        awaiting_fallback.id,
    }
    assert not {irrelevant.id, too_far.id, inactive.id, no_coords.id} & db_points.keys()
    assert (
        db_points[no_tariff.id].distance_m
        < 500
        < db_points[branch_b.id].distance_m
        < 1000
    )

    order = working_order(branch_a, boxes)
    plan = await calculate_plan(session, [order], trial_order_id=order.id)
    assert {quote.point_id for quote in plan.orders[0].assignments} == {branch_a.id}
    assert plan.trial is not None and plan.trial.best_single_point is not None
    assert {quote.point_id for quote in plan.trial.best_single_point.assignments} == {
        branch_b.id
    }
    assert plan.trial.best_single_point.store_delta_kop == -1_000
    assert any(issue.code == "NO_SERVICE" for issue in plan.coverage_warnings)


@pytest.mark.anyio
async def test_trial_keeps_other_orders_fixed_and_does_not_authorize_points_f12_f20(
    session: AsyncSession,
) -> None:
    nova = await carrier(session, "novaposhta")
    meest = await carrier(session, "meest")
    ukrposhta = await carrier(session, "ukrposhta")
    branch_a = await point(session, nova, 0)
    branch_b = await point(session, meest, 0.003)
    branch_c = await point(session, ukrposhta, 0.02, max_weight_g=None)
    first = working_order(branch_a, (parcel(1, 800), parcel(2, 1_200)))
    second = working_order(branch_b, (parcel(1, 6_000),), allow_alternatives=False)
    third = working_order(branch_c, (parcel(1, 900),), allow_alternatives=False)
    orders = (first, second, third)

    plan = await calculate_plan(session, orders, trial_order_id=first.id)
    assert plan.totals.complete and plan.totals.store_total_kop == 30_000
    assert plan.totals.handover_by_carrier_kop == {
        "novaposhta": 3_000,
        "meest": 0,
        "ukrposhta": 2_000,
    }
    assert plan.trial is not None and plan.trial.best_single_point is not None
    assert plan.trial.best_single_point.store_batch_kop == 28_000
    assert plan.trial.best_single_point.store_delta_kop == -2_000
    assert plan.trial.best_single_point.recommendation == "RECOMMENDED"
    assert {quote.point_id for quote in plan.orders[0].assignments} == {branch_a.id}

    approved = first.model_copy(
        update={"allowed_point_ids": (branch_a.id, branch_b.id)}
    )
    after_agreement = await calculate_plan(session, (approved, second, third))
    assert after_agreement.totals.store_total_kop == 28_000
    assert {quote.point_id for quote in after_agreement.orders[0].assignments} == {
        branch_b.id
    }
    assert after_agreement.baseline.totals.store_total_kop == 30_000
    assert after_agreement.baseline.delta_store_kop == -2_000


def price_table(
    defaults: dict[str, list[tuple[int, int | None, int | None]]],
) -> TariffCatalog:
    return TariffCatalog(
        version="test",
        currency="UAH",
        handover_costs={code: 0 for code in defaults},
        carriers={
            code: (
                Service(
                    code=code,
                    point_types=("branch",),
                    bands=tuple(
                        Band(
                            category=f"Up to {weight}",
                            max_weight_g=weight,
                            price_kop=price,
                            days=days,
                        )
                        for weight, price, days in bands
                    ),
                ),
            )
            for code, bands in defaults.items()
        },
    )


@pytest.mark.anyio
async def test_three_box_split_keeps_price_and_rest_of_batch_f12(
    session: AsyncSession,
) -> None:
    tariffs = price_table(
        {
            "example-a": [(2_100, 5_000, 2), (3_500, 6_000, 2)],
            "example-b": [(2_100, 3_500, 1), (3_500, 7_000, 3), (4_000, 8_000, 2)],
        }
    ).model_copy(update={"handover_costs": {"example-a": 2_000, "example-b": 3_000}})
    carrier_a = await carrier(session, "example-a")
    carrier_b = await carrier(session, "example-b")
    branch_a = await point(session, carrier_a, 0)
    branch_b = await point(session, carrier_b, 0.0072)
    selected = working_order(
        branch_a,
        (parcel(1, 700), parcel(2, 2_100), parcel(3, 3_500)),
        DeliveryPayer.CUSTOMER,
    )
    other = working_order(branch_b, (parcel(1, 4_000),), allow_alternatives=False)
    plan = await calculate_plan(
        session, [selected, other], trial_order_id=selected.id, tariffs=tariffs
    )
    trial = plan.trial
    assert trial is not None
    assert trial.best_single_point is not None and trial.best_split is not None
    known = [
        ([branch_a.id] * 3, trial.current, 16_000, 13_000, 2),
        ([branch_b.id] * 3, trial.best_single_point, 14_000, 11_000, 3),
        ([branch_b.id, branch_b.id, branch_a.id], trial.best_split, 13_000, 13_000, 2),
    ]
    for points, result, buyer, store, days in known:
        assert [quote.point_id for quote in result.assignments] == points
        assert (result.customer_kop, result.store_batch_kop, result.days) == (
            buyer,
            store,
            days,
        )
    assert [quote.point_id for quote in plan.orders[1].assignments] == [branch_b.id]


@pytest.mark.anyio
async def test_fastest_respects_buyer_price_and_known_agreement_f13_f17_f19(
    session: AsyncSession,
) -> None:
    tariffs = price_table({"slow": [(10_000, 6_000, 3)], "fast": [(10_000, 9_000, 1)]})
    slow = await point(session, await carrier(session, "slow"), 0)
    fast = await point(session, await carrier(session, "fast"), 0.002)
    optional_points = (slow.id, fast.id)
    order = working_order(slow, (parcel(1, 2_000),), allowed_point_ids=optional_points)
    store_paid = await calculate_plan(
        session, [order], strategy="FASTEST", tariffs=tariffs
    )
    assert store_paid.orders[0].assignments[0].point_id == fast.id
    min_cost = await calculate_plan(
        session, [order], strategy="MIN_COST", tariffs=tariffs
    )
    assert min_cost.orders[0].assignments[0].point_id == slow.id

    customer = order.model_copy(update={"payer": DeliveryPayer.CUSTOMER})
    customer_paid = await calculate_plan(
        session, [customer], strategy="FASTEST", tariffs=tariffs
    )
    assert customer_paid.orders[0].assignments[0].point_id == slow.id
    assert customer_paid.orders[0].customer_kop == 6_000

    promised = customer.model_copy(
        update={"allowed_point_ids": (fast.id,), "approved_customer_kop": 6_000}
    )
    review = await calculate_plan(session, [promised], tariffs=tariffs)
    assert not review.totals.complete and not review.orders[0].assignments
    assert any(
        issue.code == "DECISION_REQUIRES_REVIEW" for issue in review.orders[0].issues
    )


@pytest.mark.anyio
async def test_partial_plan_has_explicit_issue_and_no_comparison_delta_f22(
    session: AsyncSession,
) -> None:
    tariffs = price_table(
        {"known": [(10_000, 5_000, None)], "unpriced": [(10_000, None, 1)]}
    )
    known = await point(session, await carrier(session, "known"), None)
    unavailable = await point(session, await carrier(session, "unpriced"), 0.002)
    first = working_order(known, (parcel(1, 2_000),))
    second = working_order(unavailable, (parcel(1, 2_000),))
    plan = await calculate_plan(
        session,
        [first, second],
        strategy="FASTEST",
        trial_order_id=first.id,
        tariffs=tariffs,
    )
    assert not plan.totals.complete and plan.totals.store_total_kop == 5_000
    assert plan.baseline.delta_store_kop is None
    assert {issue.code for issue in plan.orders[0].issues} == {
        "NO_COMPARABLE_TIME",
        "MISSING_COORDINATES",
    }
    assert "NO_TARIFF_PRICE" in {issue.code for issue in plan.orders[1].issues}
    assert plan.trial is not None and plan.trial.best_single_point is None
    assert plan.trial.issues[0].code == "MISSING_COORDINATES"


@pytest.mark.anyio
async def test_split_falls_back_per_assigned_boxes_f11_f12(
    session: AsyncSession,
) -> None:
    tariffs = price_table(
        {
            "origin": [(2_000, 5_000, 2), (4_000, 12_000, 2)],
            "alternative": [(2_000, 4_000, 2), (4_000, 2_000, 2)],
        }
    )
    origin_carrier = await carrier(session, "origin")
    alternative_carrier = await carrier(session, "alternative")
    initial = await point(session, origin_carrier, 0)
    nearby = await point(session, alternative_carrier, 0.002, max_weight_g=1_000)
    extended = await point(session, alternative_carrier, 0.007)
    boxes = (parcel(1, 700), parcel(2, 3_000))
    order = working_order(initial, boxes, DeliveryPayer.CUSTOMER)

    plan = await calculate_plan(
        session, [order], trial_order_id=order.id, tariffs=tariffs
    )
    assert plan.trial is not None and plan.trial.best_split is not None
    assert [quote.point_id for quote in plan.trial.best_split.assignments] == [
        initial.id,
        extended.id,
    ]
    assert plan.trial.best_single_point is not None
    assert [quote.point_id for quote in plan.trial.best_single_point.assignments] == [
        extended.id
    ] * 2

    lightweight = order.model_copy(update={"parcels": (boxes[0], parcel(2, 900))})
    plan = await calculate_plan(
        session, [lightweight], trial_order_id=order.id, tariffs=tariffs
    )
    assert plan.trial is not None and plan.trial.best_split is not None
    assert {quote.point_id for quote in plan.trial.best_split.assignments} == {
        initial.id,
        nearby.id,
    }


@pytest.mark.anyio
async def test_agreement_uses_cheapest_service_within_promised_term_f13_f17(
    session: AsyncSession,
) -> None:
    services = (
        Service(
            code="economy",
            point_types=("branch",),
            bands=(Band(category="E", max_weight_g=5_000, price_kop=5_000, days=5),),
        ),
        Service(
            code="standard",
            point_types=("branch",),
            bands=(Band(category="S", max_weight_g=5_000, price_kop=7_000, days=3),),
        ),
        Service(
            code="express",
            point_types=("branch",),
            bands=(Band(category="X", max_weight_g=5_000, price_kop=10_000, days=1),),
        ),
    )
    tariffs = TariffCatalog(
        version="test",
        currency="UAH",
        carriers={"multi": services},
        handover_costs={"multi": 0, "uncovered": 0},
    )
    initial = await point(session, await carrier(session, "multi"), 0)
    order = working_order(initial, (parcel(1, 2_000),), approved_days=3)
    plan = await calculate_plan(session, [order], tariffs=tariffs)
    assert plan.orders[0].assignments[0].service_code == "standard"
    assert plan.orders[0].days == 3
    assert {quote.service_code for quote in plan.orders[0].offers} == {
        "economy",
        "standard",
        "express",
    }
    assert plan.totals.complete
    assert [(issue.code, issue.carrier_code) for issue in plan.coverage_warnings] == [
        ("NO_TARIFF_DATA", "uncovered")
    ]
    fastest = await calculate_plan(
        session, [order], strategy="FASTEST", tariffs=tariffs
    )
    assert fastest.orders[0].assignments[0].service_code == "express"
