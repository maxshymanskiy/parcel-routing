"""What-if comparison for one order: cheaper pickup points and splits than the current one.

A trial prices alternatives for a single order while every other order stays at the
plan's choice. Alternatives are the single pickup points within a radius of the order's
initial point and splits of the order's parcels between that initial point and one nearby
point. The store cost is always the cost of the whole batch (see :mod:`.costs`), so the
effect of changing carriers on handover fees is included. The functions only read their input
and recommend; they do not apply anything.
"""

from collections.abc import Mapping, Sequence
from typing import Literal, NamedTuple
from uuid import UUID

from parcel_routing.modules.catalog.schemas import Point

from .costs import FixedAssignment, Quote, compare_order_reassignment
from .optimizer import options_for_points, order_option
from .schemas import (
    Assignment,
    OrderInput,
    OrderOption,
    PlanningIssue,
    SinglePointTrialOption,
    Strategy,
    TrialOption,
    TrialResult,
)

#: Points within this distance of the order's origin sort first when ranking alternatives.
NEARBY_RADIUS_M = 500
#: Alternatives farther than this from the origin are never considered.
EXTENDED_RADIUS_M = 1_000


type PointQuotes = Mapping[UUID, tuple[Assignment, ...]]


class SplitState(NamedTuple):
    """What :func:`_split_options` must tell routes apart by.

    ``nearer_points`` is a bitmask of the earlier same-carrier points that could still take
    every parcel sent to the alternative so far, ``sides`` a bitmask of the places used
    (1: origin, 2: alternative) and ``days`` the slowest transit so far (None: unknown).
    """

    nearer_points: int
    sides: int
    days: int | None


def _split_options(
    order: OrderInput,
    origin: PointQuotes,
    alternative: PointQuotes,
    nearer: Sequence[PointQuotes],
) -> tuple[OrderOption, ...]:
    """Options that split the order between the origin and one alternative point.

    Every parcel is sent either to the origin or to the alternative, using one offer. A
    split must really use both places, and it is dropped when a ``nearer`` point (an
    earlier point of the same carrier) could take all parcels sent to the alternative,
    because that point would make the same split without being farther away.

    The search goes parcel by parcel, keeping for each :class:`SplitState` only the
    cheapest partial route, so equal states are compared by price and a state that
    differs in days or in nearer-point viability is kept apart. On equal price the route
    found first wins (origin offers before alternative offers, then offer order). The
    options come out in the order the states were first reached.
    """
    # A nearer point remains viable while it can take every box sent to the alternative.
    nearer_by_parcel = {
        parcel.id: sum(
            1 << index for index, quotes in enumerate(nearer) if quotes[parcel.id]
        )
        for parcel in order.parcels
    }
    routes = {SplitState((1 << len(nearer)) - 1, 0, 0): (0, ())}
    for parcel in order.parcels:
        choices = (
            *((1, quote) for quote in origin[parcel.id]),
            *((2, quote) for quote in alternative[parcel.id]),
        )
        next_routes = {}
        for state, (price, quotes) in routes.items():
            for side, quote in choices:
                next_state = SplitState(
                    state.nearer_points & nearer_by_parcel[parcel.id]
                    if side == 2
                    else state.nearer_points,
                    state.sides | side,
                    max(state.days, quote.days)
                    if state.days is not None and quote.days is not None
                    else None,
                )
                amount = price + quote.price_kop
                previous = next_routes.get(next_state)
                if previous is None or amount < previous[0]:
                    next_routes[next_state] = (amount, (*quotes, quote))
        routes = next_routes
    return tuple(
        order_option(quotes, order.payer)
        for state, (_, quotes) in routes.items()
        if state.sides == 3 and not state.nearer_points
    )


def _recommendation(
    current: OrderOption,
    proposed: OrderOption,
    delta: int | None,
    strategy: Strategy,
) -> Literal["RECOMMENDED", "MANAGER_DECISION", "NO_IMPROVEMENT", "INCOMPLETE"]:
    """Classify ``proposed`` against ``current`` using the store cost change ``delta``.

    Rules, first match wins: no delta is INCOMPLETE. Under ``FASTEST`` with known days on
    both sides, fewer days is RECOMMENDED and more days NO_IMPROVEMENT regardless of
    money. Otherwise a lower customer price that costs the store more is
    MANAGER_DECISION; a store saving or a lower customer price is RECOMMENDED; anything
    else is NO_IMPROVEMENT.
    """
    if delta is None:
        return "INCOMPLETE"
    if strategy == "FASTEST" and current.days is not None and proposed.days is not None:
        if proposed.days < current.days:
            return "RECOMMENDED"
        if proposed.days > current.days:
            return "NO_IMPROVEMENT"
    if proposed.customer_kop < current.customer_kop and delta > 0:
        return "MANAGER_DECISION"
    if delta < 0 or proposed.customer_kop < current.customer_kop:
        return "RECOMMENDED"
    return "NO_IMPROVEMENT"


def preview_order(
    order: OrderInput,
    points: Mapping[UUID, Point],
    quotes: Mapping[UUID, PointQuotes],
    current: OrderOption,
    fixed: Mapping[str, FixedAssignment],
    handover_costs: Mapping[str, int],
    strategy: Strategy,
    quote_issues: Mapping[UUID, tuple[PlanningIssue, ...]],
    *,
    revalidate: bool = False,
) -> TrialResult:
    """Price alternatives to the current choice for one order, without changing anything.

    ``current`` is what the batch plan chose and ``fixed`` the other orders' parcels
    around it, so every alternative's store cost is the whole batch cost (delivery plus
    handover fees) and its delta is against ``current``. The result holds the current
    option, the best single-point option, the best split between the origin and one
    nearby point, and the best option per single point. The order must allow
    alternatives (:func:`allow_preview`); otherwise only the current option comes back
    with an issue. Without origin coordinates only the origin (plus, when ``revalidate``
    is set, the points the order already names) can be priced.

    Candidates are points within :data:`EXTENDED_RADIUS_M` of the origin, taken nearest
    first. Per carrier only the first (nearest) point that can quote the whole order is
    offered as a single point, so a farther point of the same carrier does not repeat
    it. When the order has an existing choice, options that raise the customer price
    are dropped. Ranking is by customer price, then store batch cost, then known days
    first; under ``FASTEST`` with comparable days it is by days first. Ties keep the
    candidate order, which is the order described above.
    """

    def comparison_quotes(option: OrderOption) -> dict[str, Quote | None]:
        result: dict[str, Quote | None] = {
            str(parcel.id): None for parcel in order.parcels
        }
        for assignment in option.assignments:
            result[str(assignment.parcel_id)] = Quote(
                assignment.carrier_code, assignment.price_kop, assignment.days
            )
        return result

    current_quotes = comparison_quotes(current)

    def result(option: OrderOption) -> TrialOption:
        comparison = compare_order_reassignment(
            current_quotes,
            comparison_quotes(option),
            payer=order.payer,
            fixed=fixed,
            handover_costs=handover_costs,
        )
        return TrialOption(
            **option.model_dump(),
            store_batch_kop=comparison.proposed.store_batch_kop,
            store_delta_kop=comparison.store_delta_kop,
            recommendation=_recommendation(
                current, option, comparison.store_delta_kop, strategy
            ),
        )

    if not order.parcels:
        return TrialResult(
            order_id=order.id,
            current=TrialOption(
                **current.model_dump(),
                store_batch_kop=0,
                store_delta_kop=None,
                recommendation="INCOMPLETE",
            ),
            issues=(PlanningIssue(code="NO_ALLOWED_ASSIGNMENT"),),
        )
    current_result = result(current)
    if not allow_preview(order, revalidate=revalidate):
        return TrialResult(
            order_id=order.id,
            current=current_result,
            issues=(PlanningIssue(code="ALTERNATIVES_NOT_ALLOWED"),),
        )

    origin = points.get(order.initial_point_id)
    issues = []
    known_point_ids = {order.initial_point_id}
    if origin is None or origin.distance_m is None:
        issues.append(
            PlanningIssue(code="MISSING_COORDINATES", point_id=order.initial_point_id)
        )
        if not revalidate:
            return TrialResult(
                order_id=order.id, current=current_result, issues=tuple(issues)
            )
        known_point_ids.update(order.allowed_point_ids or ())
        known_point_ids.update((order.required_point_by_parcel or {}).values())
    nearest: set[str] = set()
    previous_points: dict[str, list[PointQuotes]] = {}
    single_options = (
        [current]
        if current.assignments
        and len({assignment.point_id for assignment in current.assignments}) == 1
        else []
    )
    for point_id in sorted(known_point_ids):
        if point_id in quotes:
            single_options.extend(
                options_for_points(list(quotes[point_id].values()), order.payer)
            )
    split_options = []
    for point in sorted(
        points.values(),
        key=lambda item: (
            item.distance_m is None or item.distance_m > NEARBY_RADIUS_M,
            item.distance_m if item.distance_m is not None else float("inf"),
            item.id,
        ),
    ):
        if (
            point.id == order.initial_point_id
            or point.distance_m is None
            or point.distance_m > EXTENDED_RADIUS_M
        ):
            continue
        point_quotes = quotes[point.id]
        if point.carrier_code not in nearest:
            point_options = options_for_points(list(point_quotes.values()), order.payer)
            if point_options:
                nearest.add(point.carrier_code)
                single_options.extend(point_options)
            else:
                issues.extend(quote_issues[point.id])
        if origin is not None and len(order.parcels) > 1 and any(point_quotes.values()):
            visited = previous_points.setdefault(point.carrier_code, [])
            split_options.extend(
                _split_options(order, quotes[origin.id], point_quotes, visited)
            )
            visited.append(point_quotes)

    def ranked(options: Sequence[OrderOption]) -> list[TrialOption]:
        protected = [
            result(option)
            for option in options
            if not current.assignments or option.customer_kop <= current.customer_kop
        ]
        comparable_times = (
            strategy == "FASTEST"
            and current.days is not None
            and any(option.days is not None for option in protected)
        )

        def cheapest(option: TrialOption) -> tuple[int, int]:
            return option.customer_kop, option.store_batch_kop

        if comparable_times:
            return sorted(
                protected,
                key=lambda option: (
                    option.days is None,
                    option.days or 0,
                    *cheapest(option),
                ),
            )
        return sorted(
            protected,
            key=lambda option: (
                *cheapest(option),
                option.days is None,
                option.days or 0,
            ),
        )

    ranked_single = ranked(single_options)
    ranked_split = ranked(split_options)
    by_point = {}
    for option in ranked_single:
        point_id = option.assignments[0].point_id
        if point_id not in by_point:
            by_point[point_id] = SinglePointTrialOption(
                **option.model_dump(), point_id=point_id
            )

    return TrialResult(
        order_id=order.id,
        current=current_result,
        best_single_point=ranked_single[0] if ranked_single else None,
        best_split=ranked_split[0] if ranked_split else None,
        single_point_options=tuple(by_point.values()),
        issues=tuple(dict.fromkeys(issues)),
    )


def allow_preview(order: OrderInput, *, revalidate: bool = False) -> bool:
    """Whether alternatives may be looked at for ``order``.

    Never when alternatives are off or parcels are locked. With ``revalidate`` (the
    earlier decision is stale) always otherwise. Without it, not when each parcel is
    pinned to a point or when the allowed points are one point other than the initial
    one.
    """
    if not order.allow_alternatives or order.locked_assignments:
        return False
    if revalidate:
        return True
    return order.required_point_by_parcel is None and (
        order.allowed_point_ids is None
        or len(order.allowed_point_ids) != 1
        or order.allowed_point_ids == (order.initial_point_id,)
    )
