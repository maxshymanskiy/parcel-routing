from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.modules.catalog.schemas import Point
from parcel_routing.modules.catalog.service import load_points

from .costs import FixedAssignment, Quote
from .optimizer import (
    allowed_by_strategy,
    meets_agreement,
    options_for_points,
    order_option,
    plan_totals,
    quote_cost_key,
    select_batch,
)
from .schemas import (
    Assignment,
    Baseline,
    OrderInput,
    OrderOption,
    OrderPlan,
    PlanningIssue,
    PlanResult,
    Strategy,
)
from .tariffs import TariffCatalog, demo_tariffs, quote_parcel
from .trial import EXTENDED_RADIUS_M, PointQuotes, allow_preview, preview_order

_COVERAGE_ISSUES = {
    "NO_TARIFF_DATA",
    "NO_SERVICE",
    "NO_TARIFF_PRICE",
    "NO_HANDOVER_FEE",
}


@dataclass(frozen=True, slots=True)
class PreparedOrder:
    points: dict[UUID, Point]
    quotes: dict[UUID, PointQuotes]
    quote_issues: dict[UUID, tuple[PlanningIssue, ...]]
    options: tuple[OrderOption, ...]
    baseline: OrderOption | None
    issues: tuple[PlanningIssue, ...]
    offers: tuple[Assignment, ...] = ()
    revalidation_needed: bool = False


async def _prepare_order(
    session: AsyncSession,
    order: OrderInput,
    tariffs: TariffCatalog,
    handover_costs: Mapping[str, int],
    strategy: Strategy,
    *,
    trial: bool,
) -> PreparedOrder:
    if order.locked_assignments:
        assignments = {item.parcel_id: item for item in order.locked_assignments}
        active_ids = {parcel.id for parcel in order.parcels}
        if not active_ids or not active_ids.issubset(assignments):
            return PreparedOrder(
                {}, {}, {}, (), None, (PlanningIssue(code="NO_ALLOWED_ASSIGNMENT"),)
            )
        locked = order_option(
            [assignments[parcel.id] for parcel in order.parcels], order.payer
        )
        missing_fees = tuple(
            PlanningIssue(code="NO_HANDOVER_FEE", carrier_code=carrier)
            for carrier in sorted(
                {item.carrier_code for item in locked.assignments}
                - handover_costs.keys()
            )
        )
        return PreparedOrder(
            {},
            {},
            {},
            (locked,) if not missing_fees else (),
            locked if not missing_fees else None,
            missing_fees,
            locked.assignments,
        )
    if not order.parcels:
        return PreparedOrder(
            {}, {}, {}, (), None, (PlanningIssue(code="NO_ALLOWED_ASSIGNMENT"),)
        )

    required_points = order.required_point_by_parcel
    allowed_points = order.allowed_point_ids
    stale_split = required_points is not None and any(
        parcel.id not in required_points for parcel in order.parcels
    )
    changed_decision = order.decision_needs_revalidation or stale_split
    if required_points is not None:
        allowed_points = tuple(dict.fromkeys(required_points.values()))
    if allowed_points is None:
        allowed_points = (order.initial_point_id,)

    points = await load_points(
        session,
        origin_id=order.initial_point_id,
        requested_ids=set(allowed_points),
        nearby_for=order.parcels
        if trial and allow_preview(order, revalidate=changed_decision)
        else (),
        radius_m=EXTENDED_RADIUS_M,
    )
    quotes: dict[UUID, PointQuotes] = {}
    quote_issues: dict[UUID, tuple[PlanningIssue, ...]] = {}
    for point in points.values():
        parcel_quotes = {}
        issues = []
        for parcel in order.parcels:
            assignments, errors = quote_parcel(point, parcel, tariffs, handover_costs)
            parcel_quotes[parcel.id] = assignments
            issues.extend(errors)
        quotes[point.id] = parcel_quotes
        quote_issues[point.id] = tuple(issues)

    def after_deadline(assignment: Assignment) -> bool:
        return order.approved_days is not None and (
            assignment.days is None or assignment.days > order.approved_days
        )

    if required_points is not None:
        routes = [
            tuple(
                quotes.get(required_points.get(parcel.id), {}).get(parcel.id, ())
                for parcel in order.parcels
            )
        ]
    else:
        routes = [
            tuple(quotes[point_id].values())
            for point_id in allowed_points
            if point_id in quotes
        ]
    candidates = []
    offers = []
    for route in routes:
        offers.extend(offer for group in route for offer in group)
        groups = [
            tuple(offer for offer in group if not after_deadline(offer))
            for group in route
        ]
        candidates.extend(options_for_points(groups, order.payer))

    cheapest_by_parcel = {}
    for offer in offers:
        if after_deadline(offer):
            continue
        cheapest = cheapest_by_parcel.get(offer.parcel_id)
        if cheapest is None or quote_cost_key(offer) < quote_cost_key(cheapest):
            cheapest_by_parcel[offer.parcel_id] = offer
    options = tuple(option for option in candidates if meets_agreement(order, option))
    baseline = (
        order_option(
            [
                cheapest_by_parcel[parcel.id]
                for parcel in order.parcels
                if parcel.id in cheapest_by_parcel
            ],
            order.payer,
        )
        if cheapest_by_parcel
        else None
    )
    if baseline is not None and not meets_agreement(order, baseline):
        baseline = None
    issues = [
        issue
        for point_id in allowed_points
        for issue in quote_issues.get(
            point_id, (PlanningIssue(code="POINT_MISSING", point_id=point_id),)
        )
    ]
    origin = points.get(order.initial_point_id)
    if order.allow_alternatives and (origin is None or origin.distance_m is None):
        issues.append(
            PlanningIssue(code="MISSING_COORDINATES", point_id=order.initial_point_id)
        )
    if not options:
        issues.append(
            PlanningIssue(
                code="DECISION_REQUIRES_REVIEW"
                if candidates
                or changed_decision
                or (
                    order.approved_days is not None
                    and any(all(route) for route in routes)
                )
                else "NO_ALLOWED_ASSIGNMENT"
            )
        )
    elif strategy == "FASTEST" and all(
        option.days is None for option in allowed_by_strategy(options, strategy)
    ):
        issues.append(PlanningIssue(code="NO_COMPARABLE_TIME"))
    return PreparedOrder(
        points,
        quotes,
        quote_issues,
        options,
        baseline,
        tuple(issues),
        tuple(offers),
        changed_decision and not options,
    )


async def calculate_plan(
    session: AsyncSession,
    orders: Sequence[OrderInput],
    *,
    strategy: Strategy = "MIN_COST",
    handover_costs: Mapping[str, int] | None = None,
    trial_order_id: UUID | None = None,
    tariffs: TariffCatalog | None = None,
) -> PlanResult:
    """Calculate against a server-owned batch snapshot without mutating it."""
    tariffs = tariffs or demo_tariffs()
    handover_costs = (
        tariffs.handover_costs if handover_costs is None else handover_costs
    )
    if any(fee < 0 for fee in handover_costs.values()):
        raise ValueError("Handover fees must be nonnegative")
    prepared = {}
    for order in orders:
        prepared[order.id] = await _prepare_order(
            session,
            order,
            tariffs,
            handover_costs,
            strategy,
            trial=order.id == trial_order_id,
        )
    selected_options = select_batch(
        orders,
        {
            order_id: prepared_order.options
            for order_id, prepared_order in prepared.items()
        },
        handover_costs,
        strategy,
    )
    baseline_options = {
        order_id: prepared_order.baseline
        for order_id, prepared_order in prepared.items()
        if prepared_order.baseline is not None
    }

    def present(selected: Mapping[UUID, OrderOption]) -> tuple[OrderPlan, ...]:
        return tuple(
            OrderPlan(
                **selected.get(order.id, order_option((), order.payer)).model_dump(),
                order_id=order.id,
                external_order_id=order.external_order_id,
                options=prepared[order.id].options,
                offers=prepared[order.id].offers,
                issues=prepared[order.id].issues,
            )
            for order in orders
        )

    totals = plan_totals(orders, selected_options, handover_costs)
    baseline_totals = plan_totals(orders, baseline_options, handover_costs)
    baseline = Baseline(
        orders=present(baseline_options),
        totals=baseline_totals,
        delta_store_kop=(
            totals.store_total_kop - baseline_totals.store_total_kop
            if totals.complete and baseline_totals.complete
            else None
        ),
    )

    trial = None
    selected_order = next(
        (order for order in orders if order.id == trial_order_id), None
    )
    if selected_order is not None:
        fixed = {}
        for order in orders:
            if order.id == trial_order_id:
                continue
            assignments = {
                item.parcel_id: Quote(item.carrier_code, item.price_kop, item.days)
                for item in selected_options.get(
                    order.id, order_option((), order.payer)
                ).assignments
            }
            for parcel in order.parcels:
                fixed[str(parcel.id)] = FixedAssignment(
                    order.payer, assignments.get(parcel.id)
                )
        trial_prepared = prepared[selected_order.id]
        trial = preview_order(
            selected_order,
            trial_prepared.points,
            trial_prepared.quotes,
            selected_options.get(
                selected_order.id, order_option((), selected_order.payer)
            ),
            fixed,
            handover_costs,
            strategy,
            trial_prepared.quote_issues,
            revalidate=trial_prepared.revalidation_needed,
        )
    coverage = [
        PlanningIssue(code="NO_TARIFF_DATA", carrier_code=carrier)
        for carrier in sorted(handover_costs.keys() - tariffs.carriers.keys())
    ]
    coverage.extend(
        issue
        for prepared_order in prepared.values()
        for issue in prepared_order.issues
        if issue.code in _COVERAGE_ISSUES
    )
    if trial is not None:
        coverage.extend(
            issue for issue in trial.issues if issue.code in _COVERAGE_ISSUES
        )
    return PlanResult(
        strategy=strategy,
        tariff_version=tariffs.version,
        orders=present(selected_options),
        totals=totals,
        baseline=baseline,
        coverage_warnings=tuple(dict.fromkeys(coverage)),
        trial=trial,
    )
