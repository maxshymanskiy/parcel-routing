from uuid import UUID, uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession
from test_batches import staff_password_hash as staff_password_hash
from test_cabinet import seed_pickup_point, seed_staff, sign_in

from parcel_routing.models import ShopOrder

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize("partner_payer", ["CUSTOMER", "STORE"])
async def test_partner_order_records_payer_and_protects_contact_f06_f32(
    app: FastAPI,
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    staff_password_hash: str,
    monkeypatch: pytest.MonkeyPatch,
    partner_payer: str,
) -> None:
    client = transactional_client
    partner_key = uuid4().hex
    staff, shop, _ = await seed_staff(session, partner_key, staff_password_hash)
    outsider, _, _ = await seed_staff(session, uuid4().hex, staff_password_hash)
    point = await seed_pickup_point(session)
    from parcel_routing.modules.orders.dependencies import get_order_protection
    from parcel_routing.modules.orders.protection import OrderDataProtection

    protection = OrderDataProtection(Fernet.generate_key().decode())
    monkeypatch.setitem(
        app.dependency_overrides, get_order_protection, lambda: protection
    )

    selection = await client.post(
        "/api/v1/delivery-selections",
        json={"shop_id": str(shop.id), "pickup_point_id": str(point.id)},
    )
    assert selection.status_code == 201
    contact = {"name": "Synthetic buyer", "phone": "+380000000001"}
    response = await client.post(
        "/api/v1/orders",
        headers={"Authorization": f"Bearer {partner_key}"},
        json={
            "external_order_id": "PAYER-TEST",
            "delivery_id": selection.json()["delivery_id"],
            "delivery_payer": partner_payer,
            "contact": contact,
            "items": [{"name": "Кобзар", "quantity": 1, "unit_price_kop": 32000}],
        },
    )
    assert response.status_code == 201
    order_id = UUID(response.json()["order_id"])
    order = await session.get(ShopOrder, order_id, populate_existing=True)
    assert order.delivery_payer == partner_payer
    assert b"Synthetic buyer" not in order.contact_ciphertext

    contact_url = f"/api/v1/cabinet/orders/{order_id}/contact"
    assert (await client.get(contact_url)).status_code == 401
    assert (await sign_in(client, outsider)).status_code == 204
    assert (await client.get(contact_url)).status_code == 404
    assert (await sign_in(client, staff)).status_code == 204
    view = await client.get(contact_url)
    assert view.status_code == 200 and view.json() == contact
    assert view.headers["cache-control"] == "no-store"
