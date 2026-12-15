"""Choosing delivery options for a batch of orders.

Each order first gets a few candidate options (a parcel-to-point-and-service assignment for
every parcel, see :func:`options_for_points`). Then :func:`select_batch` picks one option per
order so that the store's cost for the whole batch is lowest. The customer is never made
worse off by that search: only options at the order's lowest customer price are eligible
(:func:`allowed_by_strategy`). Money is in integer kopiyky; the functions are pure and
deterministic for the same input order.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from parcel_routing.shared.delivery import DeliveryPayer

from .schemas import Assignment, OrderInput, OrderOption, PlanTotals, Strategy


@dataclass(frozen=True, slots=True)
class BatchChoice:
    """The best known choice of one option per order for a given set of carriers."""

    routes: dict[UUID, OrderOption]
    delivery_kop: int


def order_option(
    assignments: Sequence[Assignment], payer: DeliveryPayer
) -> OrderOption:
    """Bundle assignments into an option; only a customer-paid order charges the customer.

    ``days`` is the slowest parcel, or None when there are no assignments or any parcel's
    time is unknown.
    """
    days = tuple(assignment.days for assignment in assignments)
    return OrderOption(
        assignments=tuple(assignments),
        customer_kop=(
            sum(assignment.price_kop for assignment in assignments)
            if payer is DeliveryPayer.CUSTOMER
            else 0
        ),
        days=max(days) if days and None not in days else None,
    )


def quote_cost_key(quote: Assignment) -> tuple[int, bool, int, str]:
    """Order offers for one parcel: cheaper, then known days before unknown, then faster,
    then by service code.
    """
    return quote.price_kop, quote.days is None, quote.days or 0, quote.service_code


def options_for_points(
    quote_groups: Sequence[Sequence[Assignment]],
    payer: DeliveryPayer,
) -> tuple[OrderOption, ...]:
    """Whole-order options for one route, one offer group per parcel (at most two).

    A route is a choice of where each parcel goes, and ``quote_groups`` holds the offers
    for every parcel on it. If any parcel has no offer, the route gives nothing. The first
    option takes the cheapest offer per parcel by :func:`quote_cost_key`. For a store-paid
    order a second, fastest option is added when it differs: its target is the largest of
    the per-parcel minimum days (the soonest the whole order can be complete), and each
    parcel takes its cheapest offer that is no slower than that target. It is added only
    if every parcel has at least one offer with known days. A customer-paid order never
    gets the second option, because it would raise what the customer pays.
    """
    if not quote_groups or not all(quote_groups):
        return ()
    cheapest = order_option(
        [min(group, key=quote_cost_key) for group in quote_groups], payer
    )
    if payer is DeliveryPayer.CUSTOMER:
        return (cheapest,)
    known_times = [
        [quote.days for quote in group if quote.days is not None]
        for group in quote_groups
    ]
    if not all(known_times):
        return (cheapest,)
    minimum_days = max(min(times) for times in known_times)
    fastest = order_option(
        [
            min(
                (
                    quote
                    for quote in group
                    if quote.days is not None and quote.days <= minimum_days
                ),
                key=quote_cost_key,
            )
            for group in quote_groups
        ],
        payer,
    )
    return (cheapest,) if cheapest == fastest else (cheapest, fastest)


def meets_agreement(order: OrderInput, option: OrderOption) -> bool:
    """Whether an option stays within what was agreed: the approved customer price and days.

    An unset limit is not checked. A set days limit rejects options with unknown days.
    """
    if (
        order.approved_customer_kop is not None
        and option.customer_kop > order.approved_customer_kop
    ):
        return False
    return order.approved_days is None or (
        option.days is not None and option.days <= order.approved_days
    )


def allowed_by_strategy(
    options: tuple[OrderOption, ...], strategy: Strategy
) -> tuple[OrderOption, ...]:
    """The options the optimiser may pick from for one order.

    The customer is protected first: only options with the lowest ``customer_kop`` stay,
    so the plan never raises what the customer pays to save the store money. Under
    ``FASTEST`` the survivors are narrowed again to those with the fewest known days; if
    none has known days, all survivors stay. Order of the options is preserved.
    """
    if not options:
        return ()
    min_customer_kop = min(option.customer_kop for option in options)
    protected = tuple(
        option for option in options if option.customer_kop == min_customer_kop
    )
    if strategy == "FASTEST":
        known_days = [option.days for option in protected if option.days is not None]
        if known_days:
            minimum_days = min(known_days)
            return tuple(option for option in protected if option.days == minimum_days)
    return protected


def select_batch(
    orders: Sequence[OrderInput],
    options: Mapping[UUID, tuple[OrderOption, ...]],
    handover_costs: Mapping[str, int],
    strategy: Strategy,
) -> dict[UUID, OrderOption]:
    """Pick one option per order so the store pays the least over the whole batch.

    Minimised: the store-paid delivery of the chosen options plus one handover fee per
    distinct carrier used by any of them. Customer-paid orders add no delivery cost to
    the objective, but they still count their carriers for handover fees. The options of
    each order are first cut down by :func:`allowed_by_strategy`, and an order with no
    candidate is left out of the result and out of the cost.

    The search is a dynamic programme over orders. The state is the set of carriers used
    so far, because the handover fee depends only on that set, so for each set only the
    cheapest delivery total needs to be kept (with the routes that gave it). Every
    kept state is extended with every candidate of the next order. The number of states
    is at most two to the power of the number of carriers, so the result is exact.

    Ties are decided deterministically. Within a state, a new combination replaces the
    kept one only if it is strictly cheaper, so the one reached first (earlier state,
    then earlier option, in input order) wins. Across states, the lowest total cost wins,
    then the lexicographically smallest sorted tuple of carrier codes, then the state
    created first. ``handover_costs`` must hold every carrier that appears in an option.
    """
    choices = {frozenset(): BatchChoice(routes={}, delivery_kop=0)}
    for order in orders:
        candidates = allowed_by_strategy(options[order.id], strategy)
        if not candidates:
            continue
        next_choices = {}
        for carriers, partial in choices.items():
            for option in candidates:
                used = carriers.union(
                    quote.carrier_code for quote in option.assignments
                )
                amount = partial.delivery_kop
                if order.payer is DeliveryPayer.STORE:
                    amount += sum(quote.price_kop for quote in option.assignments)
                previous = next_choices.get(used)
                if previous is None or amount < previous.delivery_kop:
                    next_choices[used] = BatchChoice(
                        routes={**partial.routes, order.id: option}, delivery_kop=amount
                    )
        choices = next_choices

    def total(item: tuple[frozenset[str], BatchChoice]) -> tuple[int, tuple[str, ...]]:
        carriers, choice = item
        return (
            choice.delivery_kop + sum(handover_costs[carrier] for carrier in carriers),
            tuple(sorted(carriers)),
        )

    return min(choices.items(), key=total)[1].routes


def plan_totals(
    orders: Sequence[OrderInput],
    selected: Mapping[UUID, OrderOption],
    handover_costs: Mapping[str, int],
) -> PlanTotals:
    """Add up a plan: store delivery, handover per carrier, and what customers pay.

    Only store-paid orders contribute to ``store_delivery_kop``; every order with a
    selected option contributes its ``customer_kop`` and its carriers, and each carrier
    is charged one handover fee in total. The plan is ``complete`` when there is at
    least one order and every order has a selected option covering all its parcels.
    """
    used: set[str] = set()
    store_delivery = 0
    customer_total = 0
    complete = bool(orders)
    for order in orders:
        option = selected.get(order.id)
        if option is None or len(option.assignments) != len(order.parcels):
            complete = False
        if option is None:
            continue
        customer_total += option.customer_kop
        used.update(quote.carrier_code for quote in option.assignments)
        if order.payer is DeliveryPayer.STORE:
            store_delivery += sum(quote.price_kop for quote in option.assignments)
    handover_by_carrier = {carrier: handover_costs[carrier] for carrier in sorted(used)}
    handover = sum(handover_by_carrier.values())
    return PlanTotals(
        store_delivery_kop=store_delivery,
        handover_kop=handover,
        handover_by_carrier_kop=handover_by_carrier,
        store_total_kop=store_delivery + handover,
        customer_total_kop=customer_total,
        complete=complete,
    )
