import pytest

from parcel_routing.modules.planning.costs import (
    FixedAssignment,
    Quote,
    compare_order_reassignment,
)
from parcel_routing.shared.delivery import DeliveryPayer


@pytest.mark.parametrize(
    ("proposed", "customer_kop", "store_kop", "days"),
    [
        (
            {
                "P1": Quote("B", 3500, 1),
                "P2": Quote("B", 3500, 1),
                "P3": Quote("B", 7000, 3),
            },
            14000,
            11000,
            3,
        ),
        (
            {
                "P1": Quote("B", 3500, 1),
                "P2": Quote("B", 3500, 1),
                "P3": Quote("A", 6000, 2),
            },
            13000,
            13000,
            2,
        ),
    ],
)
def test_three_parcel_trial_recalculates_handover_once_per_carrier_f12(
    proposed: dict[str, Quote], customer_kop: int, store_kop: int, days: int
) -> None:
    current = {
        "P1": Quote("A", 5000, 2),
        "P2": Quote("A", 5000, 2),
        "P3": Quote("A", 6000, 2),
    }
    result = compare_order_reassignment(
        current,
        proposed,
        payer=DeliveryPayer.CUSTOMER,
        fixed={"P4": FixedAssignment(DeliveryPayer.STORE, Quote("B", 8000, 2))},
        handover_costs={"A": 2000, "B": 3000},
    )

    assert result.current.customer_order_kop == 16000
    assert result.current.store_delivery_kop == 8000
    assert result.current.handover_kop == 5000
    assert result.current.store_batch_kop == 13000
    assert result.current.order_days == 2
    assert result.proposed.customer_order_kop == customer_kop
    assert result.proposed.store_batch_kop == store_kop
    assert result.proposed.order_days == days
    assert result.store_delta_kop == store_kop - 13000
    assert result.proposed.unpriced_parcel_ids == ()


def test_store_paid_trial_can_remove_an_unused_carrier_f12() -> None:
    result = compare_order_reassignment(
        {"P1": Quote("A", 8000, 2)},
        {"P1": Quote("B", 9000, 2)},
        payer=DeliveryPayer.STORE,
        fixed={"P2": FixedAssignment(DeliveryPayer.STORE, Quote("B", 10000, 2))},
        handover_costs={"A": 3000, "B": 0},
    )

    assert result.current.customer_order_kop == result.proposed.customer_order_kop == 0
    assert result.current.store_batch_kop == 21000
    assert result.proposed.store_batch_kop == 19000
    assert result.store_delta_kop == -2000


def test_missing_price_preserves_partial_total_without_a_store_delta_f22() -> None:
    result = compare_order_reassignment(
        {"P1": Quote("A", 8000, 2), "P2": Quote("A", 10000, 2)},
        {"P1": Quote("B", 9000, 1), "P2": None},
        payer=DeliveryPayer.STORE,
        fixed={},
        handover_costs={"A": 3000, "B": 0},
    )

    assert result.current.store_batch_kop == 21000
    assert result.proposed.store_batch_kop == 9000
    assert result.proposed.unpriced_parcel_ids == ("P2",)
    assert result.proposed.order_days is None
    assert result.store_delta_kop is None


def test_unknown_time_does_not_prevent_price_comparison_f20() -> None:
    result = compare_order_reassignment(
        {"P1": Quote("A", 8000, 2)},
        {"P1": Quote("B", 9000, None)},
        payer=DeliveryPayer.STORE,
        fixed={"P2": FixedAssignment(DeliveryPayer.CUSTOMER, Quote("B", 10000, 2))},
        handover_costs={"A": 0, "B": 3000},
    )

    assert result.proposed.order_days is None
    assert result.proposed.store_delivery_kop == 9000
    assert result.proposed.handover_kop == 3000
    assert result.store_delta_kop == 1000


def test_cannot_compare_a_different_parcel_set() -> None:
    with pytest.raises(ValueError, match="same order parcels"):
        compare_order_reassignment(
            {"P1": Quote("A", 8000, 2)},
            {"P2": Quote("A", 8000, 2)},
            payer=DeliveryPayer.STORE,
            fixed={},
            handover_costs={"A": 0},
        )
