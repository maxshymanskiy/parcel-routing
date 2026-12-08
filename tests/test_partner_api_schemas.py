import json

import pytest
from pydantic import ValidationError

from parcel_routing.modules.orders.schemas import (
    DeliverySelectionMessage,
    OrderCancellation,
    OrderReceipt,
    OrderSubmission,
)


@pytest.fixture
def checkout_payload():
    return {
        "external_order_id": "DEMO-1042",
        "delivery_payer": "STORE",
        "delivery_id": "demo-selection-17",
        "contact": {"name": "Олена", "phone": "+380000000000"},
        "items": [{"name": "Кобзар", "quantity": 2, "unit_price_kop": 32000}],
        "allow_alternatives": True,
    }


def test_widget_selection_returns_opaque_delivery_id():
    message = '{"type":"delivery.selected","delivery_id":"demo-selection-17"}'

    selection = DeliverySelectionMessage.model_validate_json(message)

    assert selection.model_dump(mode="json") == json.loads(message)


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"type": "delivery.cancelled", "delivery_id": "demo-selection-17"}, "type"),
        ({"type": "delivery.selected", "delivery_id": ""}, "delivery_id"),
        ({"type": "delivery.selected", "delivery_id": " \t\n"}, "delivery_id"),
        ({"type": "delivery.selected"}, "delivery_id"),
    ],
)
def test_widget_selection_requires_event_type_and_delivery_id(payload, field):
    with pytest.raises(ValidationError) as error:
        DeliverySelectionMessage.model_validate(payload)

    assert error.value.errors()[0]["loc"] == (field,)


def test_checkout_payload_round_trips_as_json(checkout_payload):
    submission = OrderSubmission.model_validate_json(json.dumps(checkout_payload))

    assert submission.model_dump(mode="json") == checkout_payload


def test_checkout_trims_surrounding_whitespace(checkout_payload):
    checkout_payload["contact"]["phone"] = "(032)  000-00-00"
    padded_payload = {
        **checkout_payload,
        "external_order_id": "  DEMO-1042\t",
        "delivery_id": "\n demo-selection-17  ",
        "contact": {"name": "  Олена  ", "phone": "  (032)  000-00-00\n"},
    }

    submission = OrderSubmission.model_validate(padded_payload)

    assert submission.model_dump(mode="json") == checkout_payload


def test_checkout_defaults_alternatives_and_keeps_contact_phone(checkout_payload):
    checkout_payload.pop("allow_alternatives")
    checkout_payload["delivery_payer"] = "CUSTOMER"
    checkout_payload["delivery_id"] = "018/A:demo"
    checkout_payload["contact"]["phone"] = "(032) 000-00-00"

    submission = OrderSubmission.model_validate(checkout_payload)

    assert submission.model_dump(mode="json") == {
        **checkout_payload,
        "allow_alternatives": False,
    }


@pytest.mark.parametrize(
    ("field", "value", "location"),
    [
        ("external_order_id", 1042, ("external_order_id",)),
        ("delivery_payer", "CARRIER", ("delivery_payer",)),
        ("allow_alternatives", "false", ("allow_alternatives",)),
        ("contact", {"phone": "+380000000000"}, ("contact", "name")),
        ("contact", {"name": "Олена", "phone": 380000000000}, ("contact", "phone")),
        ("contact", {"name": "Олена", "phone": " \t\n"}, ("contact", "phone")),
        ("items", [], ("items",)),
        (
            "items",
            [{"name": " ", "quantity": 1, "unit_price_kop": 100}],
            ("items", 0, "name"),
        ),
        (
            "items",
            [{"name": "Кобзар", "quantity": 0, "unit_price_kop": 100}],
            ("items", 0, "quantity"),
        ),
        (
            "items",
            [{"name": "Кобзар", "quantity": "1", "unit_price_kop": 100}],
            ("items", 0, "quantity"),
        ),
        (
            "items",
            [{"name": "Кобзар", "quantity": 1, "unit_price_kop": -1}],
            ("items", 0, "unit_price_kop"),
        ),
        (
            "items",
            [{"name": "Кобзар", "quantity": 1, "unit_price_kop": 100, "sku": "K-1"}],
            ("items", 0, "sku"),
        ),
    ],
)
def test_checkout_rejects_invalid_values(checkout_payload, field, value, location):
    with pytest.raises(ValidationError) as error:
        OrderSubmission.model_validate({**checkout_payload, field: value})

    assert error.value.errors()[0]["loc"] == location


def test_checkout_requires_the_packing_list(checkout_payload):
    checkout_payload.pop("items")

    with pytest.raises(ValidationError) as error:
        OrderSubmission.model_validate(checkout_payload)

    assert error.value.errors()[0]["loc"] == ("items",)


def test_cancellation_uses_the_external_order_number():
    payload = '{"external_order_id":"DEMO-1042"}'

    assert OrderCancellation.model_validate_json(payload).model_dump_json() == payload


@pytest.mark.parametrize("status", ["ACCEPTED", "CANCELLED"])
def test_order_receipt_returns_only_public_order_id_and_status(status):
    payload = {"order_id": "demo-order-42", "status": status}

    receipt = OrderReceipt.model_validate({**payload, "shop_id": "internal-shop-1"})

    assert receipt.model_dump(mode="json") == payload


def test_order_receipt_rejects_unknown_status():
    with pytest.raises(ValidationError) as error:
        OrderReceipt.model_validate({"order_id": "demo-order-42", "status": "PENDING"})

    assert error.value.errors()[0]["loc"] == ("status",)
