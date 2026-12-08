from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from test_cabinet import LOGIN, LOGOUT, ORDERS, seed_pickup_point, seed_staff
from test_partner_applications import APPLICATION_DATA, APPLICATION_URL

from parcel_routing.core.security import hash_shop_key
from parcel_routing.modules.auth.models import Shop, StaffAccount
from parcel_routing.modules.orders.protection import OrderDataProtection
from parcel_routing.modules.partner_applications.models import PartnerApplication

pytestmark = pytest.mark.anyio
REVIEW = "/api/v1/cabinet/service/partner-applications"
ACCEPT = f"{APPLICATION_URL}/accept-invite"
INTEGRATION = "/api/v1/cabinet/integration"
KEY = f"{INTEGRATION}/key"
ORIGIN = "https://checkout.example.com:8443"
PASSWORD = "A synthetic partner onboarding password"


@pytest.fixture(scope="module")
def staff_hash() -> str:
    from parcel_routing.core.security import password_helper

    return password_helper.hash(PASSWORD)


async def submit_application(client: httpx.AsyncClient) -> tuple[str, str]:
    email = f"owner-{uuid4()}@example.com"
    response = await client.post(
        APPLICATION_URL, json=APPLICATION_DATA | {"email": email}
    )
    assert response.status_code == 201
    return response.json()["id"], email


async def sign_in(client: httpx.AsyncClient, login: str) -> None:
    response = await client.post(LOGIN, data={"username": login, "password": PASSWORD})
    assert response.status_code == 204


async def sign_in_operator(
    client: httpx.AsyncClient, session: AsyncSession, staff_hash: str
) -> None:
    operator = StaffAccount(
        login=f"operator-{uuid4()}@example.com",
        password_hash=staff_hash,
        is_service_operator=True,
    )
    session.add(operator)
    await session.flush()
    await sign_in(client, operator.login)


async def issue_invite(
    client: httpx.AsyncClient, application: str, *, resend=False
) -> str:
    response = await client.post(
        f"{REVIEW}/{application}/invite",
        json={"checkout_origin": ORIGIN, "resend": resend},
    )
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    deadline = datetime.fromisoformat(response.json()["expires_at"])
    assert (
        timedelta(days=6, hours=23) < deadline - datetime.now(UTC) <= timedelta(days=7)
    )
    return response.json()["token"]


async def test_owner_activates_shop_and_places_first_order_f31(
    app: FastAPI,
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    staff_hash: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from parcel_routing.modules.orders.dependencies import get_order_protection

    protection = OrderDataProtection(Fernet.generate_key().decode("ascii"))
    monkeypatch.setitem(
        app.dependency_overrides, get_order_protection, lambda: protection
    )

    client = transactional_client
    application_id, email = await submit_application(client)
    await sign_in_operator(client, session, staff_hash)
    assert (await client.get(ORDERS)).status_code == 403
    listing = await client.get(REVIEW)
    assert listing.headers["Cache-Control"] == "no-store"
    assert (
        next(row for row in listing.json()["items"] if row["id"] == application_id)[
            "status"
        ]
        == "pending"
    )
    invalid_origin = await client.post(
        f"{REVIEW}/{application_id}/invite", json={"checkout_origin": f"{ORIGIN}/path"}
    )
    assert invalid_origin.status_code == 422

    token = await issue_invite(client, application_id)
    application = await session.get(PartnerApplication, UUID(application_id))
    assert application is not None
    assert application.invite_token_hash == hash_shop_key(token)
    assert application.shop_id is None
    assert (
        await client.post(
            f"{REVIEW}/{application_id}/invite", json={"checkout_origin": ORIGIN}
        )
    ).status_code == 409
    assert (await client.post(LOGOUT)).status_code == 204

    assert (
        await client.post(ACCEPT, json={"token": token, "password": "too short"})
    ).json() == {"detail": "INVALID_INVITE_PASSWORD"}
    assert (
        await client.post(ACCEPT, json={"token": token, "password": PASSWORD})
    ).status_code == 204
    assert (
        await client.post(ACCEPT, json={"token": token, "password": PASSWORD})
    ).status_code == 410
    await session.refresh(application)
    assert application.status == "active"
    assert application.shop_id is not None
    assert application.invite_token_hash is None
    assert application.invite_expires_at is None

    await sign_in(client, email)
    assert (await client.get(REVIEW)).status_code == 403
    info = (await client.get(INTEGRATION)).json()
    shop_id = str(application.shop_id)
    assert info["shop_id"] == shop_id
    assert info["allowed_origin"] == ORIGIN
    assert info["can_manage_key"] is True and info["has_key"] is False
    widget = await client.get(
        info["widget_url"] + "&origin=https://untrusted.example.com"
    )
    assert widget.status_code == 200
    assert widget.headers["Content-Security-Policy"] == f"frame-ancestors {ORIGIN}"

    key_response = await client.post(KEY, json={"replace": False})
    assert key_response.status_code == 200
    assert key_response.headers["Cache-Control"] == "no-store"
    key = key_response.json()["key"]
    shop = await session.get(Shop, application.shop_id)
    assert shop is not None and shop.integration_key_hash == hash_shop_key(key)
    key_state = (await client.get(INTEGRATION)).json()
    assert key_state["has_key"] is True and key not in str(key_state)
    assert (await client.post(KEY, json={"replace": False})).status_code == 409

    point = await seed_pickup_point(session)
    draft = await client.post(
        "/api/v1/delivery-selections",
        json={"shop_id": shop_id, "pickup_point_id": str(point.id)},
    )
    assert draft.status_code == 201
    order = {
        "delivery_id": draft.json()["delivery_id"],
        "external_order_id": "F31-001",
        "delivery_payer": "CUSTOMER",
        "contact": {"name": "Test Buyer", "phone": "+380000000001"},
        "items": [{"name": "Кобзар", "quantity": 1, "unit_price_kop": 32000}],
    }
    headers = {"Authorization": f"Bearer {key}"}
    assert (
        await client.post("/api/v1/orders", headers=headers, json=order)
    ).status_code == 201
    orders = (await client.get(ORDERS)).json()["items"]
    assert [entry["external_order_id"] for entry in orders] == ["F31-001"]

    replacement = await client.post(KEY, json={"replace": True})
    assert replacement.status_code == 200
    assert (
        await client.post("/api/v1/orders", headers=headers, json=order)
    ).status_code == 401
    new_headers = {"Authorization": f"Bearer {replacement.json()['key']}"}
    assert (
        await client.post("/api/v1/orders", headers=new_headers, json=order)
    ).status_code == 200


async def test_invite_expiry_and_reissue_f31(
    transactional_client: httpx.AsyncClient, session: AsyncSession, staff_hash: str
) -> None:
    client = transactional_client
    application_id, _ = await submit_application(client)
    assert (await client.get(REVIEW)).status_code == 401
    assert (await client.post(KEY, json={})).status_code == 401
    await sign_in_operator(client, session, staff_hash)
    old_token = await issue_invite(client, application_id)
    new_token = await issue_invite(client, application_id, resend=True)
    assert old_token != new_token
    result = await client.post(ACCEPT, json={"token": old_token, "password": PASSWORD})
    assert (
        result.json() == {"detail": "INVITE_UNAVAILABLE"} and result.status_code == 410
    )

    await session.execute(
        update(PartnerApplication)
        .where(PartnerApplication.id == UUID(application_id))
        .values(invite_expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    expired = await client.post(ACCEPT, json={"token": new_token, "password": PASSWORD})
    assert expired.status_code == 410
    assert expired.json() == result.json()
    final_token = await issue_invite(client, application_id, resend=True)
    assert (
        await client.post(ACCEPT, json={"token": final_token, "password": PASSWORD})
    ).status_code == 204
    assert (
        await client.post(
            f"{REVIEW}/{application_id}/invite",
            json={
                "checkout_origin": ORIGIN,
                "resend": True,
            },
        )
    ).status_code == 409
    count = await session.scalar(
        select(func.count())
        .select_from(PartnerApplication)
        .where(
            PartnerApplication.id == UUID(application_id),
            PartnerApplication.shop_id.is_not(None),
        )
    )
    assert count == 1


async def test_manager_cannot_review_or_replace_key_f31(
    transactional_client: httpx.AsyncClient, session: AsyncSession, staff_hash: str
) -> None:
    client = transactional_client
    key = str(uuid4())
    account, shop, _ = await seed_staff(session, key, staff_hash)
    application_id, _ = await submit_application(client)
    await sign_in(client, account.login)
    assert (await client.get(REVIEW)).status_code == 403
    assert (
        await client.post(
            f"{REVIEW}/{application_id}/invite", json={"checkout_origin": ORIGIN}
        )
    ).status_code == 403
    assert (await client.get(INTEGRATION)).json()["can_manage_key"] is False
    assert (await client.post(KEY, json={"replace": True})).status_code == 403
    await session.refresh(shop)
    assert shop.integration_key_hash == hash_shop_key(key)


async def test_duplicate_owner_does_not_activate_second_shop_f31(
    transactional_client: httpx.AsyncClient, session: AsyncSession, staff_hash: str
) -> None:
    client = transactional_client
    first_id, email = await submit_application(client)
    repeated = await client.post(
        APPLICATION_URL, json=APPLICATION_DATA | {"email": email}
    )
    repeated_id = repeated.json()["id"]
    await sign_in_operator(client, session, staff_hash)
    first = await issue_invite(client, first_id)
    second = await issue_invite(client, repeated_id)
    assert (
        await client.post(ACCEPT, json={"token": first, "password": PASSWORD})
    ).status_code == 204
    conflict = await client.post(ACCEPT, json={"token": second, "password": PASSWORD})
    assert conflict.status_code == 409 and conflict.json() == {
        "detail": "OWNER_LOGIN_UNAVAILABLE"
    }
    application = await session.get(PartnerApplication, UUID(repeated_id))
    assert application is not None and application.shop_id is None
