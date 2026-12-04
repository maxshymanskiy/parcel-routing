from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession
from test_batches import staff_password_hash as staff_password_hash
from test_cabinet import seed_pickup_point, seed_staff, sign_in

from parcel_routing.models import ShopOrder
from parcel_routing.modules.orders.schemas import DeliveryPayer

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    ("server_payer", "browser_payer"),
    [(None, "STORE"), ("STORE", "CUSTOMER")],
)
async def test_checkout_uses_server_payer_and_protects_contact_f06_f32(
    app: FastAPI,
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    staff_password_hash: str,
    monkeypatch: pytest.MonkeyPatch,
    server_payer: str | None,
    browser_payer: str,
) -> None:
    client = transactional_client
    partner_key = uuid4().hex
    staff, shop, _ = await seed_staff(session, partner_key, staff_password_hash)
    outsider, _, _ = await seed_staff(session, uuid4().hex, staff_password_hash)
    point = await seed_pickup_point(session)
    monkeypatch.setenv("DEMO_STORE__SHOP_ID", str(shop.id))
    monkeypatch.setenv("DEMO_STORE__SHOP_KEY", partner_key)
    monkeypatch.setenv("DEMO_STORE__PARCEL_ROUTING_ORIGIN", "https://routing.example")
    monkeypatch.delenv("DEMO_STORE__DELIVERY_PAYER", raising=False)
    if server_payer:
        monkeypatch.setenv("DEMO_STORE__DELIVERY_PAYER", server_payer)

    from parcel_routing.demo_store.config import DemoSettings, settings
    from parcel_routing.demo_store.dependencies import get_partner_client
    from parcel_routing.demo_store.main import app as bookstore_app
    from parcel_routing.modules.orders.dependencies import get_order_protection
    from parcel_routing.modules.orders.protection import OrderDataProtection

    expected = server_payer or "CUSTOMER"
    assert DemoSettings().delivery_payer == expected
    monkeypatch.setattr(settings, "delivery_payer", DeliveryPayer(expected))
    protection = OrderDataProtection(Fernet.generate_key().decode())
    monkeypatch.setitem(
        app.dependency_overrides, get_order_protection, lambda: protection
    )

    async def forward_to_routing() -> AsyncIterator[httpx.AsyncClient]:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app),
            base_url="https://routing.example",
            headers={"Authorization": f"Bearer {partner_key}"},
        ) as partner:
            yield partner

    monkeypatch.setitem(
        bookstore_app.dependency_overrides, get_partner_client, forward_to_routing
    )
    selection = await client.post(
        "/api/v1/delivery-selections",
        json={"shop_id": str(shop.id), "pickup_point_id": str(point.id)},
    )
    assert selection.status_code == 201
    contact = {"name": "Synthetic buyer", "phone": "+380000000001"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(bookstore_app),
        base_url="https://bookshop.example",
    ) as buyer:
        demo = await buyer.get("/demo")
        response = await buyer.post(
            "/checkout",
            json={
                "external_order_id": "PAYER-TEST",
                "delivery_id": selection.json()["delivery_id"],
                "delivery_payer": browser_payer,
                "contact": contact,
            },
        )

    assert demo.status_code == 200 and "Демо віджета доставки" in demo.text
    assert response.status_code == 201
    order_id = UUID(response.json()["order_id"])
    order = await session.get(ShopOrder, order_id, populate_existing=True)
    assert order.delivery_payer == expected
    assert b"Synthetic buyer" not in order.contact_ciphertext

    contact_url = f"/api/v1/cabinet/orders/{order_id}/contact"
    assert (await client.get(contact_url)).status_code == 401
    assert (await sign_in(client, outsider)).status_code == 204
    assert (await client.get(contact_url)).status_code == 404
    assert (await sign_in(client, staff)).status_code == 204
    view = await client.get(contact_url)
    assert view.status_code == 200 and view.json() == contact
    assert view.headers["cache-control"] == "no-store"
