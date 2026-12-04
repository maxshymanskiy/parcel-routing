from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi_users.password import PasswordHelper
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.models import (
    CabinetAccessToken,
    Carrier,
    PickupPoint,
    Shop,
    ShopMember,
    StaffAccount,
)
from parcel_routing.partner_api.protection import OrderDataProtection, hash_shop_key

pytestmark = pytest.mark.anyio
CABINET = "/api/v1/cabinet"
LOGIN = f"{CABINET}/auth/login"
LOGOUT = f"{CABINET}/auth/logout"
ORDERS = f"{CABINET}/orders"
COOKIE = "parcel_routing_cabinet"
PASSWORD = "A local cabinet test password"


@pytest.fixture(scope="module")
def password_hash() -> str:
    return PasswordHelper().hash(PASSWORD)


async def seed_staff(
    session: AsyncSession, shop_key: str, password_hash: str
) -> tuple[StaffAccount, Shop, ShopMember]:
    shop = Shop(
        name="Cabinet test shop",
        access_enabled=True,
        integration_key_hash=hash_shop_key(shop_key),
    )
    account = StaffAccount(login=f"Manager-{uuid4()}", password_hash=password_hash)
    session.add_all([shop, account])
    await session.flush()
    membership = ShopMember(
        shop_id=shop.id, account_id=account.id, role="manager", active=True
    )
    session.add(membership)
    await session.flush()
    return account, shop, membership


async def sign_in(client: httpx.AsyncClient, account: StaffAccount) -> httpx.Response:
    return await client.post(
        LOGIN, data={"username": account.login, "password": PASSWORD}
    )


async def test_login_cookie_and_server_side_logout_f01(
    transactional_client: httpx.AsyncClient, session: AsyncSession, password_hash: str
) -> None:
    account, _, _ = await seed_staff(session, str(uuid4()), password_hash)
    assert (await transactional_client.get(ORDERS)).status_code == 401

    failed = await transactional_client.post(
        LOGIN, data={"username": account.login, "password": "wrong password"}
    )
    assert failed.status_code == 400
    assert failed.json() == {"detail": "LOGIN_BAD_CREDENTIALS"}

    response = await sign_in(transactional_client, account)
    assert response.status_code == 204
    flags = response.headers["Set-Cookie"].lower().split("; ")
    assert {
        "httponly",
        "secure",
        "samesite=lax",
        "max-age=86400",
        f"path={CABINET}",
    } <= set(flags)
    token = transactional_client.cookies.get(COOKIE)
    assert token
    assert (await transactional_client.get(ORDERS)).json() == {
        "items": [],
        "next_offset": None,
    }

    logout = await transactional_client.post(LOGOUT)
    assert logout.status_code == 204
    assert "Max-Age=0" in logout.headers["Set-Cookie"]
    assert (
        await session.scalar(
            select(CabinetAccessToken.token).where(CabinetAccessToken.token == token)
        )
        is None
    )
    replay = await transactional_client.get(
        ORDERS, headers={"Cookie": f"{COOKIE}={token}"}
    )
    assert replay.status_code == 401


async def test_database_rejects_expired_cookie_f01(
    transactional_client: httpx.AsyncClient, session: AsyncSession, password_hash: str
) -> None:
    account, _, _ = await seed_staff(session, str(uuid4()), password_hash)
    assert (await sign_in(transactional_client, account)).status_code == 204
    await session.execute(
        update(CabinetAccessToken)
        .where(CabinetAccessToken.user_id == account.id)
        .values(created_at=datetime.now(UTC) - timedelta(hours=24, seconds=1))
    )
    assert (await transactional_client.get(ORDERS)).status_code == 401


@pytest.mark.parametrize("disabled", ["shop", "membership"])
async def test_cabinet_checks_current_shop_access_f32(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    password_hash: str,
    disabled: str,
) -> None:
    account, shop, membership = await seed_staff(session, str(uuid4()), password_hash)
    assert (await sign_in(transactional_client, account)).status_code == 204

    if disabled == "shop":
        shop.access_enabled = False
    else:
        membership.active = False
    await session.flush()
    denied = await transactional_client.get(ORDERS)
    assert denied.status_code == 403
    assert denied.json() == {"detail": "CABINET_ACCESS_UNAVAILABLE"}
    assert (await sign_in(transactional_client, account)).status_code == 400


async def test_checkout_purchase_appears_only_in_its_cabinet_f06_f32_f34(
    app: FastAPI,
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    password_hash: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from parcel_routing.partner_api.dependencies import get_order_protection

    protection = OrderDataProtection(Fernet.generate_key().decode("ascii"))
    monkeypatch.setitem(
        app.dependency_overrides, get_order_protection, lambda: protection
    )
    key_a, key_b = str(uuid4()), str(uuid4())
    account_a, shop_a, _ = await seed_staff(session, key_a, password_hash)
    account_b, shop_b, _ = await seed_staff(session, key_b, password_hash)
    carrier = Carrier(adapter_code=f"cabinet-{uuid4()}", delengine_company_id=uuid4())
    session.add(carrier)
    await session.flush()
    point = PickupPoint(
        carrier_id=carrier.id,
        source="fixture",
        external_id=str(uuid4()),
        city_katottg="UA00000000000000202",
        point_type="branch",
        address="Cabinet test address",
        active=True,
        snapshot_at=datetime.now(UTC),
    )
    session.add(point)
    await session.flush()

    async def choose_point(shop: Shop) -> str:
        response = await transactional_client.post(
            "/api/v1/delivery-selections",
            json={"shop_id": str(shop.id), "pickup_point_id": str(point.id)},
        )
        assert response.status_code == 201
        return response.json()["delivery_id"]

    async def accept(shop: Shop, key: str, number: str) -> str:
        body = {
            "delivery_id": await choose_point(shop),
            "external_order_id": number,
            "delivery_payer": "STORE",
            "contact": {"name": "Test Buyer", "phone": "+380000000001"},
            "allow_alternatives": True,
        }
        headers = {"Authorization": f"Bearer {key}"}
        created = await transactional_client.post(
            "/api/v1/orders", headers=headers, json=body
        )
        repeated = await transactional_client.post(
            "/api/v1/orders", headers=headers, json=body
        )
        assert created.status_code == 201 and repeated.status_code == 200
        assert repeated.json() == created.json()
        return created.json()["order_id"]

    order_a1 = await accept(shop_a, key_a, "BOOK-1")
    order_a2 = await accept(shop_a, key_a, "BOOK-2")
    order_b = await accept(shop_b, key_b, "BOOK-1")
    await choose_point(shop_a)

    assert (await sign_in(transactional_client, account_a)).status_code == 204
    response = await transactional_client.get(ORDERS, params={"limit": 1})
    assert response.status_code == 200
    first = response.json()
    assert first == {
        "items": [
            {
                "order_id": order_a1,
                "external_order_id": "BOOK-1",
                "pickup_point_id": str(point.id),
                "pickup_point_address": "Cabinet test address",
                "delivery_payer": "STORE",
                "allow_alternatives": True,
            }
        ],
        "next_offset": 1,
    }
    second = (
        await transactional_client.get(
            ORDERS, params={"limit": 1, "offset": first["next_offset"]}
        )
    ).json()
    assert [item["order_id"] for item in second["items"]] == [order_a2]
    assert second["next_offset"] is None

    cancelled = await transactional_client.post(
        "/api/v1/orders/cancellations",
        json={"external_order_id": "BOOK-2"},
        headers={"Authorization": f"Bearer {key_a}"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json() == {"order_id": order_a2, "status": "CANCELLED"}
    remaining = (await transactional_client.get(ORDERS)).json()
    assert [item["order_id"] for item in remaining["items"]] == [order_a1]

    assert (await sign_in(transactional_client, account_b)).status_code == 204
    other = (await transactional_client.get(ORDERS)).json()
    assert [item["order_id"] for item in other["items"]] == [order_b]
