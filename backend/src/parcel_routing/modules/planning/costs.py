"""What a plan costs the customer and the store, and how two plans compare.

All amounts are integer kopiyky. The customer pays delivery only for orders whose payer is
the customer; for store-paid orders the store pays delivery. The store always pays a
handover fee once per carrier it hands parcels to in the batch, however many parcels or
orders that carrier takes. Fees come from the caller's ``handover_costs`` mapping
(carrier code to fee), not from the quotes.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from parcel_routing.shared.delivery import DeliveryPayer


@dataclass(frozen=True, slots=True)
class Quote:
    """The price and transit time one carrier asks for one parcel."""

    carrier_id: str
    price_kop: int
    days: int | None

    def __post_init__(self) -> None:
        if self.price_kop < 0 or (self.days is not None and self.days < 0):
            raise ValueError("Price and transit time must be nonnegative")


@dataclass(frozen=True, slots=True)
class FixedAssignment:
    """A parcel outside the compared order: who pays, and its quote (None: unpriced)."""

    payer: DeliveryPayer
    quote: Quote | None


@dataclass(frozen=True, slots=True)
class PlanCosts:
    """The money and time of one scenario, split by who pays.

    ``customer_order_kop`` and the order's share of ``store_delivery_kop`` depend on the
    order's payer. ``store_delivery_kop`` also holds the store-paid fixed parcels, and
    ``order_days`` is None unless every parcel of the order has a priced quote with known
    days. ``unpriced_parcel_ids`` is sorted and includes unpriced fixed parcels.
    """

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
    """Both scenarios of :func:`compare_order_reassignment` and the store's cost change."""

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
    """Price one scenario: the order's quotes plus the fixed parcels around it.

    The order's delivery price is charged to the customer or to the store, never to both,
    depending on ``payer``. Each fixed parcel adds its price to the store only when its own
    payer is the store. The store additionally pays one handover fee for every distinct
    carrier that appears among the order's quotes and the priced fixed parcels; a carrier
    without a nonnegative fee in ``handover_costs`` is an error. Unpriced parcels add no
    price and no carrier.
    """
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
    """Compare two priced scenarios for the same order, with the rest held fixed.

    ``current`` and ``proposed`` must cover exactly the same parcels, and none of them may
    be among the ``fixed`` parcels of other orders. The delta is the proposed store batch
    cost (store-paid delivery plus handover fees) minus the current one, so a negative
    delta is a saving. It is None as soon as any parcel in either scenario is unpriced,
    because the two totals would not be comparable.
    """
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
