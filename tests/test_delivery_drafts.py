from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.models import Carrier, PickupPoint, Shop, ShopOrder

pytestmark = pytest.mark.anyio
SELECTIONS_URL = "/api/v1/delivery-selections"


@pytest.fixture
async def client(
    app: FastAPI, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[httpx.AsyncClient]:
    from parcel_routing.db_helper import db_helper

    connection = await session.connection()

    async def request_session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(
            bind=connection, join_transaction_mode="create_savepoint"
        ) as request_session:
            yield request_session

    monkeypatch.setitem(
        app.dependency_overrides, db_helper.get_session, request_session
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://test"
    ) as client:
        yield client


@pytest.fixture
async def inputs(session: AsyncSession) -> tuple[list[Shop], list[PickupPoint]]:
    shops = [
        Shop(
            name="Draft test shop",
            access_enabled=enabled,
            integration_key_hash=str(uuid4()),
        )
        for enabled in (True, True, False)
    ]
    carrier = Carrier(adapter_code=f"draft-{uuid4()}", delengine_company_id=uuid4())
    session.add_all([*shops, carrier])
    await session.flush()
    points = [
        PickupPoint(
            carrier_id=carrier.id,
            source="fixture",
            external_id=str(uuid4()),
            city_katottg="UA00000000000000101",
            point_type="branch",
            active=active,
            snapshot_at=datetime.now(UTC),
        )
        for active in (True, False)
    ]
    session.add_all(points)
    await session.flush()
    return shops, points


async def test_selection_creates_separate_drafts_per_enabled_shop_f04(
    client: httpx.AsyncClient,
    session: AsyncSession,
    inputs: tuple[list[Shop], list[PickupPoint]],
) -> None:
    (first_shop, second_shop, _), (active_point, _) = inputs
    started_at = datetime.now(UTC)
    delivery_ids = set()
    for shop in (first_shop, second_shop):
        response = await client.post(
            SELECTIONS_URL,
            json={"shop_id": str(shop.id), "pickup_point_id": str(active_point.id)},
        )
        assert response.status_code == 201
        receipt = response.json()
        delivery_id = UUID(receipt["delivery_id"])
        expires_at = datetime.fromisoformat(receipt["expires_at"])
        draft = await session.scalar(
            select(ShopOrder).where(ShopOrder.delivery_id == delivery_id)
        )
        assert draft is not None
        assert draft.id != delivery_id
        assert draft.shop_id == shop.id
        assert draft.initial_pickup_point_id == active_point.id
        assert draft.state == "draft"
        assert draft.draft_expires_at == expires_at
        assert started_at + timedelta(minutes=30) <= expires_at
        assert expires_at <= datetime.now(UTC) + timedelta(minutes=30)
        delivery_ids.add(delivery_id)

    assert len(delivery_ids) == 2


async def test_unavailable_shop_or_point_creates_no_draft_f04(
    client: httpx.AsyncClient,
    session: AsyncSession,
    inputs: tuple[list[Shop], list[PickupPoint]],
) -> None:
    (enabled_shop, _, disabled_shop), (active_point, inactive_point) = inputs
    for shop_id, point_id in (
        (enabled_shop.id, inactive_point.id),
        (disabled_shop.id, active_point.id),
        (uuid4(), active_point.id),
        (enabled_shop.id, uuid4()),
    ):
        response = await client.post(
            SELECTIONS_URL,
            json={"shop_id": str(shop_id), "pickup_point_id": str(point_id)},
        )
        assert response.status_code == 404
        assert response.json() == {"detail": "DELIVERY_SELECTION_UNAVAILABLE"}

    drafts = await session.scalars(
        select(ShopOrder).where(
            ShopOrder.shop_id.in_((enabled_shop.id, disabled_shop.id))
        )
    )
    assert drafts.all() == []


async def test_selection_rejects_checkout_or_expiry_fields_f04(app: FastAPI) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://test"
    ) as client:
        response = await client.post(
            SELECTIONS_URL,
            json={
                "shop_id": str(uuid4()),
                "pickup_point_id": str(uuid4()),
                "external_order_id": "BOOK-1042",
                "expires_at": "2026-12-04T23:00:00Z",
            },
        )

    assert response.status_code == 422
    assert {tuple(error["loc"]) for error in response.json()["detail"]} == {
        ("body", "external_order_id"),
        ("body", "expires_at"),
    }
