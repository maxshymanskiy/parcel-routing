from collections.abc import Mapping
from dataclasses import dataclass

from parcel_routing.partner_api.schemas import DeliveryPayer


@dataclass(frozen=True, slots=True)
class Quote:
    carrier_id: str
    price_kop: int
    days: int | None

    def __post_init__(self) -> None:
        if self.price_kop < 0 or (self.days is not None and self.days < 0):
            raise ValueError("Price and transit time must be nonnegative")


@dataclass(frozen=True, slots=True)
class FixedAssignment:
    payer: DeliveryPayer
    quote: Quote | None


@dataclass(frozen=True, slots=True)
class PlanCosts:
    customer_order_kop: int
    store_delivery_kop: int
    handover_kop: int
    order_days: int | None
    unpriced_parcel_ids: tuple[str, ...]

    @property
    def store_batch_kop(self) -> int:
        return self.store_delivery_kop + self.handover_kop


@dataclass(frozen=True, slots=True)
class CostComparison:
    current: PlanCosts
    proposed: PlanCosts
    store_delta_kop: int | None


def _calculate_costs(
    order: Mapping[str, Quote | None],
    *,
    payer: DeliveryPayer,
    fixed: Mapping[str, FixedAssignment],
    handover_costs: Mapping[str, int],
) -> PlanCosts:
    order_quotes = [quote for quote in order.values() if quote is not None]
    carriers = {quote.carrier_id for quote in order_quotes}
    unpriced = [parcel_id for parcel_id, quote in order.items() if quote is None]
    order_price = sum(quote.price_kop for quote in order_quotes)
    customer_price = order_price if payer is DeliveryPayer.CUSTOMER else 0
    store_delivery = order_price if payer is DeliveryPayer.STORE else 0

    for parcel_id, assignment in fixed.items():
        quote = assignment.quote
        if quote is None:
            unpriced.append(parcel_id)
            continue
        carriers.add(quote.carrier_id)
        if assignment.payer is DeliveryPayer.STORE:
            store_delivery += quote.price_kop

    handover_kop = 0
    for carrier in sorted(carriers):
        fee = handover_costs.get(carrier)
        if fee is None or fee < 0:
            raise ValueError(f"Missing or invalid handover fee for carrier {carrier}")
        handover_kop += fee

    known_days = [quote.days for quote in order_quotes if quote.days is not None]
    return PlanCosts(
        customer_order_kop=customer_price,
        store_delivery_kop=store_delivery,
        handover_kop=handover_kop,
        order_days=max(known_days) if len(known_days) == len(order) else None,
        unpriced_parcel_ids=tuple(sorted(unpriced)),
    )


def compare_order_reassignment(
    current: Mapping[str, Quote | None],
    proposed: Mapping[str, Quote | None],
    *,
    payer: DeliveryPayer,
    fixed: Mapping[str, FixedAssignment],
    handover_costs: Mapping[str, int],
) -> CostComparison:
    """Compare two priced scenarios for the same order, with the rest held fixed."""
    if not current or current.keys() != proposed.keys():
        raise ValueError("Both scenarios must include the same order parcels")
    if current.keys() & fixed.keys():
        raise ValueError("Order parcels cannot also appear among fixed assignments")

    current_costs = _calculate_costs(
        current, payer=payer, fixed=fixed, handover_costs=handover_costs
    )
    proposed_costs = _calculate_costs(
        proposed, payer=payer, fixed=fixed, handover_costs=handover_costs
    )
    store_delta = None
    if not (current_costs.unpriced_parcel_ids or proposed_costs.unpriced_parcel_ids):
        store_delta = proposed_costs.store_batch_kop - current_costs.store_batch_kop

    return CostComparison(current_costs, proposed_costs, store_delta)
