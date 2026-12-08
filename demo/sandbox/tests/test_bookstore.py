import json
from collections.abc import AsyncIterator
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

pytestmark = pytest.mark.anyio
CITY = "UA56060470010041018"
STORE_ORIGIN = "https://bookshop.example"
ROUTING_ORIGIN = "https://routing.example"
DEMO_SHOP_ID = "74b0804a-1ce3-41d3-9d67-04d6b5f11543"


@pytest.fixture(params=["CUSTOMER", "STORE"])
def demo_app(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> FastAPI:
    monkeypatch.setenv("DEMO_STORE__SHOP_ID", DEMO_SHOP_ID)
    monkeypatch.setenv("DEMO_STORE__SHOP_KEY", "test-private-demo-key")
    monkeypatch.setenv("DEMO_STORE__PARCEL_ROUTING_ORIGIN", ROUTING_ORIGIN)
    if request.param == "STORE":
        monkeypatch.setenv("DEMO_STORE__DELIVERY_PAYER", "STORE")
    else:
        monkeypatch.delenv("DEMO_STORE__DELIVERY_PAYER", raising=False)
    from parcel_routing_demo.bookstore.config import DemoSettings, settings
    from parcel_routing_demo.bookstore.main import app

    monkeypatch.setattr(settings, "delivery_payer", DemoSettings().delivery_payer)
    return app


async def test_bookstore_embeds_widget_without_exposing_its_server_key_f29(
    demo_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_routing_demo.bookstore.config import settings
    from parcel_routing_demo.bookstore.dependencies import get_partner_client

    upstream_requests = []
    forwarded_payers = []
    forwarded_items = []

    def partner(request: httpx.Request) -> httpx.Response:
        upstream_requests.append(request.url.path)
        cancelled = request.url.path.endswith("/cancellations")
        if not cancelled:
            body = json.loads(request.content)
            forwarded_payers.append(body["delivery_payer"])
            forwarded_items.append(body["items"])
            assert "cart" not in body
        return httpx.Response(
            200 if cancelled else 201,
            json={
                "order_id": "test-order",
                "status": "CANCELLED" if cancelled else "ACCEPTED",
            },
        )

    async def mock_partner_client() -> AsyncIterator[httpx.AsyncClient]:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(partner), base_url=ROUTING_ORIGIN
        ) as client:
            yield client

    monkeypatch.setitem(
        demo_app.dependency_overrides, get_partner_client, mock_partner_client
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(demo_app), base_url=STORE_ORIGIN
    ) as client:
        page = await client.get("/")
        script = await client.get("/assets/store.js")
        order = await client.post(
            "/checkout",
            json={
                "external_order_id": "DEMO-1042",
                "delivery_id": str(uuid4()),
                "delivery_payer": "STORE"
                if settings.delivery_payer == "CUSTOMER"
                else "CUSTOMER",
                "contact": {"name": "Test Customer", "phone": "+380000000000"},
                "cart": [
                    {"book_id": "kobzar", "quantity": 1},
                    {"book_id": "misto", "quantity": 1},
                    {"book_id": "kobzar", "quantity": 1},
                ],
            },
        )
        unknown = await client.post(
            "/checkout",
            json={
                "external_order_id": "DEMO-1043",
                "delivery_id": str(uuid4()),
                "contact": {"name": "Test Customer", "phone": "+380000000000"},
                "cart": [{"book_id": "not-in-catalog", "quantity": 1}],
            },
        )
        cancellation = await client.post(
            "/checkout/cancel", json={"external_order_id": "DEMO-1042"}
        )

    assert page.status_code == script.status_code == 200
    assert (
        f"{ROUTING_ORIGIN}/widget?shop_id={DEMO_SHOP_ID}&amp;city_katottg={CITY}"
        in page.text
    )
    assert "test-private-demo-key" not in page.text + script.text
    assert order.status_code == 201 and order.json()["status"] == "ACCEPTED"
    assert (
        cancellation.status_code == 200 and cancellation.json()["status"] == "CANCELLED"
    )
    assert upstream_requests == ["/api/v1/orders", "/api/v1/orders/cancellations"]
    assert forwarded_payers == [settings.delivery_payer]
    assert forwarded_items == [
        [
            {
                "name": "Кобзар — Тарас Шевченко",
                "quantity": 2,
                "unit_price_kop": 36000,
            },
            {
                "name": "Місто — Валер’ян Підмогильний",
                "quantity": 1,
                "unit_price_kop": 32000,
            },
        ]
    ]
    assert unknown.status_code == 422
    assert "&quot;id&quot;: &quot;kobzar&quot;" in page.text
    assert 'id="payer"' not in page.text
    assert "delivery_payer" not in script.text
    payer_label = "магазин" if settings.delivery_payer == "STORE" else "покупець"
    assert f"Доставку оплачує {payer_label}." in page.text
