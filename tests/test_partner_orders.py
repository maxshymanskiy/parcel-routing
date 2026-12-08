import asyncio
import os
from base64 import urlsafe_b64encode
from datetime import UTC, datetime, timedelta
from hmac import digest
from uuid import UUID, uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.core.security import hash_shop_key
from parcel_routing.models import Carrier, OrderItem, PickupPoint, Shop, ShopOrder
from parcel_routing.modules.orders.protection import OrderDataProtection
from parcel_routing.modules.orders.schemas import OrderContact

pytestmark = pytest.mark.anyio
ORDERS = "/api/v1/orders"
CANCELLATIONS = f"{ORDERS}/cancellations"
REFERENCE = {"external_order_id": "BOOK-1042"}
TEST_MASTER_KEY = bytes(range(32))


def authorization(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def purchase(delivery_id: str) -> dict[str, object]:
    return REFERENCE | {
        "delivery_id": delivery_id,
        "delivery_payer": "CUSTOMER",
        "contact": {"name": "Test Buyer", "phone": "+380000000001"},
        "items": [{"name": "Кобзар", "quantity": 1, "unit_price_kop": 32000}],
    }


async def choose_point(client: httpx.AsyncClient, shop_id: UUID, point_id: UUID) -> str:
    response = await client.post(
        "/api/v1/delivery-selections",
        json={"shop_id": str(shop_id), "pickup_point_id": str(point_id)},
    )
    assert response.status_code == 201
    return response.json()["delivery_id"]


async def seed_partner(
    session: AsyncSession, key: str, *, enabled: bool = True
) -> Shop:
    shop = Shop(
        name=f"Test {uuid4()}",
        access_enabled=enabled,
        integration_key_hash=hash_shop_key(key),
    )
    session.add(shop)
    await session.flush()
    return shop


async def seed_point(session: AsyncSession) -> PickupPoint:
    carrier = Carrier(adapter_code=f"order-{uuid4()}", delengine_company_id=uuid4())
    session.add(carrier)
    await session.flush()
    point = PickupPoint(
        carrier_id=carrier.id,
        source="fixture",
        external_id=str(uuid4()),
        city_katottg="UA00000000000000201",
        point_type="branch",
        active=True,
        snapshot_at=datetime.now(UTC),
    )
    session.add(point)
    await session.flush()
    return point


@pytest.fixture
def protection(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> OrderDataProtection:
    from parcel_routing.modules.orders.dependencies import get_order_protection

    protector = OrderDataProtection(urlsafe_b64encode(TEST_MASTER_KEY).decode("ascii"))
    monkeypatch.setitem(
        app.dependency_overrides, get_order_protection, lambda: protector
    )
    return protector


async def test_submission_consumes_draft_and_retries_original_purchase_f06(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    protection: OrderDataProtection,
) -> None:
    key = str(uuid4())
    headers = authorization(key)
    shop = await seed_partner(session, key)
    point = await seed_point(session)
    delivery_id = await choose_point(transactional_client, shop.id, point.id)
    prior_id = await session.scalar(
        select(ShopOrder.id).where(ShopOrder.delivery_id == UUID(delivery_id))
    )
    submitted = purchase(delivery_id)
    created = await transactional_client.post(ORDERS, headers=headers, json=submitted)
    assert created.status_code == 201
    assert created.json() == {"order_id": str(prior_id), "status": "ACCEPTED"}

    order = await session.get(ShopOrder, prior_id)
    assert order is not None
    assert order.shop_id == shop.id
    assert order.initial_pickup_point_id == point.id
    assert order.state == "accepted"
    assert order.external_order_id == "BOOK-1042"
    assert order.delivery_payer == "CUSTOMER"
    assert order.allow_alternatives is False
    assert order.contact_ciphertext is not None
    contact_key = urlsafe_b64encode(
        digest(TEST_MASTER_KEY, b"parcel-routing/order-contact/v1", "sha256")
    )
    assert OrderContact.model_validate_json(
        Fernet(contact_key).decrypt(order.contact_ciphertext)
    ) == (OrderContact(name="Test Buyer", phone="+380000000001"))
    assert (
        order.submission_fingerprint is not None
        and len(order.submission_fingerprint) == 32
    )

    edited_contact = protection.encrypt_contact(
        OrderContact(name="Edited", phone="+380000000002")
    )
    order.contact_ciphertext = edited_contact
    order.draft_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await session.flush()
    retried = await transactional_client.post(
        ORDERS,
        headers=headers,
        json=submitted
        | {
            "external_order_id": " BOOK-1042 ",
            "contact": {"name": " Test Buyer ", "phone": " +380000000001 "},
            "allow_alternatives": False,
        },
    )
    changed = await transactional_client.post(
        ORDERS, headers=headers, json=submitted | {"allow_alternatives": True}
    )
    recomposed = await transactional_client.post(
        ORDERS,
        headers=headers,
        json=submitted
        | {"items": [{"name": "Кобзар", "quantity": 2, "unit_price_kop": 32000}]},
    )
    assert retried.status_code == 200
    assert retried.json() == created.json()
    assert changed.status_code == 409
    assert changed.json() == {"detail": "ORDER_SUBMISSION_CONFLICT"}
    assert recomposed.status_code == 409
    await session.refresh(order)
    assert order.contact_ciphertext == edited_contact


async def test_orders_are_scoped_by_authenticated_shop_and_draft_f32(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    protection: OrderDataProtection,
) -> None:
    key_a, key_b = str(uuid4()), str(uuid4())
    shop_a = await seed_partner(session, key_a)
    shop_b = await seed_partner(session, key_b)
    point = await seed_point(session)
    delivery_a = await choose_point(transactional_client, shop_a.id, point.id)
    delivery_b = await choose_point(transactional_client, shop_b.id, point.id)
    expired_id = await choose_point(transactional_client, shop_a.id, point.id)
    expired = await session.scalar(
        select(ShopOrder).where(ShopOrder.delivery_id == UUID(expired_id))
    )
    assert expired is not None
    expired.draft_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await session.flush()

    for unavailable in (delivery_b, expired_id, "unavailable"):
        denied = await transactional_client.post(
            ORDERS, headers=authorization(key_a), json=purchase(unavailable)
        )
        assert denied.status_code == 422
        assert denied.json() == {"detail": "DELIVERY_SELECTION_UNAVAILABLE"}

    first = await transactional_client.post(
        ORDERS, headers=authorization(key_a), json=purchase(delivery_a)
    )
    other = await transactional_client.post(
        ORDERS, headers=authorization(key_b), json=purchase(delivery_b)
    )
    assert first.status_code == other.status_code == 201
    assert first.json()["order_id"] != other.json()["order_id"]
    used = await transactional_client.post(
        ORDERS,
        headers=authorization(key_a),
        json=purchase(delivery_a) | {"external_order_id": "another purchase"},
    )
    assert used.status_code == 422
    assert used.json() == {"detail": "DELIVERY_SELECTION_UNAVAILABLE"}

    cancelled = await transactional_client.post(
        CANCELLATIONS, headers=authorization(key_a), json=REFERENCE
    )
    assert cancelled.status_code == 200
    assert cancelled.json() == first.json() | {"status": "CANCELLED"}
    for key, delivery_id, expected in (
        (key_a, delivery_a, cancelled.json()),
        (key_b, delivery_b, other.json()),
    ):
        retry = await transactional_client.post(
            ORDERS, headers=authorization(key), json=purchase(delivery_id)
        )
        assert retry.status_code == 200
        assert retry.json() == expected


async def test_cancellation_before_purchase_reserves_order_and_consumes_late_draft_f34(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    protection: OrderDataProtection,
) -> None:
    key = str(uuid4())
    headers = authorization(key)
    shop = await seed_partner(session, key)
    point = await seed_point(session)
    first = await transactional_client.post(
        CANCELLATIONS, headers=headers, json=REFERENCE
    )
    repeated = await transactional_client.post(
        CANCELLATIONS, headers=headers, json=REFERENCE
    )
    assert first.status_code == repeated.status_code == 200
    assert first.json() == repeated.json()
    assert first.json()["status"] == "CANCELLED"
    reserved = await session.get(ShopOrder, UUID(first.json()["order_id"]))
    assert reserved is not None and reserved.delivery_id is None

    delivery_id = await choose_point(transactional_client, shop.id, point.id)
    late = await transactional_client.post(
        ORDERS, headers=headers, json=purchase(delivery_id)
    )
    assert late.status_code == 200
    assert late.json() == first.json()
    await session.refresh(reserved)
    assert reserved.delivery_id == UUID(delivery_id)
    assert reserved.initial_pickup_point_id == point.id
    assert reserved.contact_ciphertext is None
    assert reserved.state == "cancelled"
    consumed = await transactional_client.post(
        ORDERS,
        headers=headers,
        json=purchase(delivery_id) | {"external_order_id": "another purchase"},
    )
    assert consumed.status_code == 422


async def test_both_events_require_an_enabled_shop_key(
    transactional_client: httpx.AsyncClient, session: AsyncSession
) -> None:
    disabled_key = str(uuid4())
    await seed_partner(session, disabled_key, enabled=False)
    for path, body in ((ORDERS, purchase("unavailable")), (CANCELLATIONS, REFERENCE)):
        for headers in ({}, authorization(disabled_key), authorization(str(uuid4()))):
            denied = await transactional_client.post(path, headers=headers, json=body)
            assert denied.status_code == 401
            assert denied.headers["WWW-Authenticate"] == "Bearer"
            assert denied.json() == {"detail": "INVALID_SHOP_KEY"}


async def test_intake_without_protection_leaves_the_selection_available(
    app: FastAPI,
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from parcel_routing.modules.orders.dependencies import get_order_protection

    monkeypatch.setitem(app.dependency_overrides, get_order_protection, lambda: None)
    key = str(uuid4())
    shop = await seed_partner(session, key)
    point = await seed_point(session)
    delivery_id = await choose_point(transactional_client, shop.id, point.id)

    response = await transactional_client.post(
        ORDERS, headers=authorization(key), json=purchase(delivery_id)
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "ORDER_INTAKE_UNAVAILABLE"}
    draft = await session.scalar(
        select(ShopOrder).where(ShopOrder.delivery_id == UUID(delivery_id))
    )
    assert draft is not None and draft.state == "draft"


async def test_concurrent_submission_and_cancellation_keep_one_order(
    app: FastAPI, protection: OrderDataProtection
) -> None:
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("set TEST_DATABASE_URL to run concurrent order events")
    from parcel_routing.db_helper import db_helper

    key = str(uuid4())
    async with app.router.lifespan_context(app):
        async with db_helper.factory_session.begin() as session:
            shop = await seed_partner(session, key)
            point = await seed_point(session)
            shop_id, point_id, carrier_id = shop.id, point.id, point.carrier_id
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app),
                base_url="http://test",
                headers=authorization(key),
            ) as client:
                delivery_id = await choose_point(client, shop_id, point_id)
                first, second, cancelled = await asyncio.gather(
                    client.post(ORDERS, json=purchase(delivery_id)),
                    client.post(ORDERS, json=purchase(delivery_id)),
                    client.post(CANCELLATIONS, json=REFERENCE),
                )
                retry = await client.post(ORDERS, json=purchase(delivery_id))
            assert sorted((first.status_code, second.status_code)) in (
                [200, 200],
                [200, 201],
            )
            assert cancelled.status_code == retry.status_code == 200
            assert cancelled.json() == retry.json()
            assert cancelled.json()["status"] == "CANCELLED"
            identifiers = {
                response.json()["order_id"] for response in (first, second, cancelled)
            }
            assert len(identifiers) == 1
            async with db_helper.factory_session() as session:
                rows = (
                    await session.scalars(
                        select(ShopOrder).where(ShopOrder.shop_id == shop_id)
                    )
                ).all()
                assert len(rows) == 1 and rows[0].state == "cancelled"
        finally:
            async with db_helper.factory_session.begin() as session:
                await session.execute(
                    delete(OrderItem).where(
                        OrderItem.order_id.in_(
                            select(ShopOrder.id).where(ShopOrder.shop_id == shop_id)
                        )
                    )
                )
                await session.execute(
                    delete(ShopOrder).where(ShopOrder.shop_id == shop_id)
                )
                await session.execute(
                    delete(PickupPoint).where(PickupPoint.id == point_id)
                )
                await session.execute(delete(Carrier).where(Carrier.id == carrier_id))
                await session.execute(delete(Shop).where(Shop.id == shop_id))
