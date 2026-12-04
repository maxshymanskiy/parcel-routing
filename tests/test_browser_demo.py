import json
from collections.abc import AsyncIterator
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from pydantic import TypeAdapter
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.models import Shop
from parcel_routing.web.origin import BrowserOrigin

pytestmark = pytest.mark.anyio
CITY = "UA56060470010041018"
STORE_ORIGIN = "https://bookshop.example"
ROUTING_ORIGIN = "https://routing.example"
DEMO_SHOP_ID = "74b0804a-1ce3-41d3-9d67-04d6b5f11543"


async def test_widget_uses_only_the_configured_parent_origin_f04(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from parcel_routing.config import settings

    shop = Shop(
        name="Widget test", integration_key_hash=str(uuid4()), access_enabled=True
    )
    session.add(shop)
    await session.flush()
    params = {"shop_id": str(shop.id), "city_katottg": CITY}
    assert (await transactional_client.get("/widget", params=params)).status_code == 404

    origin = TypeAdapter(BrowserOrigin).validate_python(STORE_ORIGIN)
    monkeypatch.setitem(settings.widget_origins, shop.id, origin)
    page = await transactional_client.get(
        "/widget", params=params | {"origin": "https://unregistered.example"}
    )
    assert page.status_code == 200
    assert page.headers["Content-Security-Policy"] == f"frame-ancestors {STORE_ORIGIN}"
    assert f'data-origin="{STORE_ORIGIN}"' in page.text
    assert "unregistered.example" not in page.text

    shop.access_enabled = False
    await session.flush()
    assert (await transactional_client.get("/widget", params=params)).status_code == 404


async def test_cabinet_shell_and_assets_are_served(app: FastAPI) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url=ROUTING_ORIGIN
    ) as client:
        page = await client.get("/cabinet")
        script = await client.get("/assets/cabinet.js")
        css = await client.get("/assets/browser.css")

    assert page.status_code == 200
    assert page.headers["Content-Security-Policy"] == "frame-ancestors 'none'"
    assert 'id="login-form"' in page.text
    assert script.status_code == css.status_code == 200


@pytest.fixture
def demo_app(monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    monkeypatch.setenv("DEMO_STORE__SHOP_ID", DEMO_SHOP_ID)
    monkeypatch.setenv("DEMO_STORE__SHOP_KEY", "test-private-demo-key")
    monkeypatch.setenv("DEMO_STORE__PARCEL_ROUTING_ORIGIN", ROUTING_ORIGIN)
    monkeypatch.delenv("DEMO_STORE__DELIVERY_PAYER", raising=False)
    from parcel_routing.demo_store.main import app

    return app


async def test_bookstore_embeds_widget_without_exposing_its_server_key_f29(
    demo_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_routing.demo_store.dependencies import get_partner_client

    upstream_requests = []
    forwarded_payers = []

    def partner(request: httpx.Request) -> httpx.Response:
        upstream_requests.append(request.url.path)
        cancelled = request.url.path.endswith("/cancellations")
        if not cancelled:
            forwarded_payers.append(json.loads(request.content)["delivery_payer"])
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
                "delivery_payer": "STORE",
                "contact": {"name": "Test Customer", "phone": "+380000000000"},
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
    assert forwarded_payers == ["CUSTOMER"]
    assert 'id="payer"' not in page.text
    assert "delivery_payer" not in script.text
    assert "Доставку оплачує покупець." in page.text
