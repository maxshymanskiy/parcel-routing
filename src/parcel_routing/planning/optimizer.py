from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

from parcel_routing.partner_api.schemas import DeliveryPayer

from .schemas import Assignment, OrderInput, OrderOption, PlanTotals, Strategy


@dataclass(frozen=True, slots=True)
class BatchChoice:
    routes: dict[UUID, OrderOption]
    delivery_kop: int


def order_option(
    assignments: Sequence[Assignment], payer: DeliveryPayer
) -> OrderOption:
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
    return quote.price_kop, quote.days is None, quote.days or 0, quote.service_code


def options_for_points(
    quote_groups: Sequence[Sequence[Assignment]],
    payer: DeliveryPayer,
) -> tuple[OrderOption, ...]:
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
