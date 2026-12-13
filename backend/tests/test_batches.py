import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi_users.password import PasswordHelper
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from test_cabinet import PASSWORD, seed_pickup_point, seed_staff, sign_in

from parcel_routing.models import Batch, Carrier, Parcel, PickupPoint, Shop, ShopOrder
from parcel_routing.modules.orders.batches.exceptions import OrderAlreadyInBatch
from parcel_routing.modules.orders.batches.schemas import CreateBatch
from parcel_routing.modules.orders.batches.service import BatchService
from parcel_routing.modules.orders.plans.models import RouteLock

pytestmark = pytest.mark.anyio
BATCHES = "/api/v1/cabinet/batches"
ORDERS = "/api/v1/cabinet/orders"


@pytest.fixture(scope="module")
def staff_password_hash() -> str:
    return PasswordHelper().hash(PASSWORD)


async def prepared_order(
    session: AsyncSession, shop: Shop, point: PickupPoint, weights: list[int | None]
) -> ShopOrder:
    order = ShopOrder(
        shop_id=shop.id,
        state="preparing",
        delivery_id=uuid4(),
        initial_pickup_point_id=point.id,
        external_order_id=f"book-{uuid4()}",
        draft_expires_at=datetime.now(UTC) + timedelta(minutes=30),
        delivery_payer="STORE",
        allow_alternatives=False,
        contact_ciphertext=b"synthetic",
        submission_fingerprint=b"synthetic",
    )
    session.add(order)
    await session.flush()
    session.add_all(
        [
            Parcel(order_id=order.id, number=number, weight_g=weight)
            for number, weight in enumerate(weights, start=1)
        ]
    )
    await session.flush()
    return order


async def test_batch_operations_validate_shop_packing_and_revision_f10_f32(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    staff_password_hash: str,
) -> None:
    client = transactional_client
    account, shop, _ = await seed_staff(session, uuid4().hex, staff_password_hash)
    outsider, other_shop, _ = await seed_staff(
        session, uuid4().hex, staff_password_hash
    )
    point = await seed_pickup_point(session)
    first = await prepared_order(session, shop, point, [2700, 1100])
    second = await prepared_order(session, shop, point, [800])
    incomplete = await prepared_order(session, shop, point, [None])
    foreign = await prepared_order(session, other_shop, point, [1000])

    assert (await client.get(BATCHES)).status_code == 401
    assert (await sign_in(client, account)).status_code == 204

    blocked = await client.post(
        BATCHES, json={"order_ids": [str(first.id), str(incomplete.id)]}
    )
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "ORDER_NOT_READY"
    assert await session.scalar(select(func.count()).select_from(Batch)) == 0
    assert (await client.get(BATCHES)).json() == {"items": []}
    preparing = {
        item["order_id"]: item
        for item in (await client.get(f"{ORDERS}?state=preparing")).json()["items"]
    }
    assert preparing[str(first.id)]["parcel_count"] == 2
    assert preparing[str(first.id)]["ready_for_batch"] is True
    assert preparing[str(incomplete.id)]["ready_for_batch"] is False
    assert str(foreign.id) not in preparing

    created = await client.post(BATCHES, json={"order_ids": [str(first.id)]})
    assert created.status_code == 201
    batch = created.json()
    assert batch["strategy"] == "MIN_COST"
    assert batch["order_count"] == 1
    listed = (await client.get(BATCHES)).json()["items"]
    assert {item["id"]: item["created_at"] for item in listed}[batch["id"]] == batch[
        "created_at"
    ]
    grouped = batch["orders"][0]
    assert grouped["order_id"] == str(first.id)
    assert [box["weight_g"] for box in grouped["parcels"]] == [2700, 1100]
    assert (await client.get(f"{ORDERS}?state=preparing")).json()["items"]
    assert str(first.id) not in {
        item["order_id"]
        for item in (await client.get(f"{ORDERS}?state=preparing")).json()["items"]
    }

    path = f"{BATCHES}/{batch['id']}"
    add = {"revision": batch["revision"], "order_ids": [str(second.id)]}
    assert (await sign_in(client, outsider)).status_code == 204
    assert (await client.get(path)).status_code == 404
    assert (await client.get(BATCHES)).json() == {"items": []}
    assert (
        await client.patch(
            path, json={"revision": batch["revision"], "strategy": "FASTEST"}
        )
    ).status_code == 404

    assert (await sign_in(client, account)).status_code == 204
    foreign_add = await client.post(
        f"{path}/orders",
        json={"revision": batch["revision"], "order_ids": [str(foreign.id)]},
    )
    assert foreign_add.status_code == 404
    adding = await client.post(f"{path}/orders", json=add)
    assert adding.status_code == 200
    updated = adding.json()
    assert updated["revision"] == batch["revision"] + 1
    assert {order["order_id"] for order in updated["orders"]} == {
        str(first.id),
        str(second.id),
    }
    assert (await client.post(f"{path}/orders", json=add)).status_code == 409
    assert (await client.post(BATCHES, json={"order_ids": [str(first.id)]})).json()[
        "detail"
    ] == "ORDER_ALREADY_IN_BATCH"

    strategy = await client.patch(
        path, json={"revision": updated["revision"], "strategy": "FASTEST"}
    )
    assert strategy.status_code == 200
    revision = strategy.json()["revision"]
    assert revision == updated["revision"] + 1
    assert strategy.json()["strategy"] == "FASTEST"
    assert (
        await client.patch(path, json={"revision": revision, "strategy": "FASTEST"})
    ).json()["revision"] == revision

    packing_path = f"{ORDERS}/{first.id}/parcels"
    assert (
        await client.put(
            packing_path, json={"packing_revision": 0, "parcels": [{"weight_g": 1600}]}
        )
    ).status_code == 409
    assert (
        await client.delete(
            f"{path}/orders/{first.id}", params={"revision": updated["revision"]}
        )
    ).status_code == 409
    detach = await client.post(
        f"{ORDERS}/{first.id}/preparation",
        json={"batch_id": batch["id"], "batch_revision": revision},
    )
    assert detach.status_code == 200
    assert len(detach.json()["parcels"]) == 2
    assert (
        await client.put(
            packing_path, json={"packing_revision": 0, "parcels": [{"weight_g": 3800}]}
        )
    ).status_code == 200
    current = (await client.get(path)).json()
    assert current["revision"] == revision + 1
    assert [order["order_id"] for order in current["orders"]] == [str(second.id)]
    removed = await client.delete(
        f"{path}/orders/{second.id}", params={"revision": current["revision"]}
    )
    assert removed.json()["order_count"] == 0


async def test_handover_progress_and_partner_cancellation_f34_f40(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    staff_password_hash: str,
) -> None:
    client = transactional_client
    key = uuid4().hex
    account, shop, _ = await seed_staff(session, key, staff_password_hash)
    outsider, _, _ = await seed_staff(session, uuid4().hex, staff_password_hash)
    point = await seed_pickup_point(session)
    order = await prepared_order(session, shop, point, [2600, 1900, 900])
    assert (await sign_in(client, account)).status_code == 204
    batch = (await client.post(BATCHES, json={"order_ids": [str(order.id)]})).json()
    first, second, third = [box["id"] for box in batch["orders"][0]["parcels"]]
    handover = f"{ORDERS}/{order.id}/handover"
    batch_path = f"{BATCHES}/{batch['id']}"
    revision = batch["revision"]

    assert (await sign_in(client, outsider)).status_code == 204
    assert (
        await client.post(handover, json={"parcel_ids": [first]})
    ).status_code == 404
    assert (await sign_in(client, account)).status_code == 204

    invalid = await client.post(handover, json={"parcel_ids": [first, str(uuid4())]})
    assert invalid.status_code == 422
    assert (await client.get(batch_path)).json()["orders"][0]["parcels"][0][
        "handed_over_at"
    ] is None
    marked = await client.post(handover, json={"parcel_ids": [first, second]})
    assert marked.status_code == 200
    assert marked.json() == {
        "order_id": str(order.id),
        "handed_over_count": 2,
        "parcel_count": 3,
        "is_complete": False,
        "batch_revision": revision + 1,
        "batch_closed": False,
    }
    saved = (await client.get(batch_path)).json()["orders"][0]["parcels"]
    assert saved[0]["handed_over_at"] == saved[1]["handed_over_at"]
    assert saved[0]["handed_over_at"]
    assert saved[2]["handed_over_at"] is None
    assert (
        await client.post(handover, json={"parcel_ids": [first, second]})
    ).json() == marked.json()
    assert (await client.get(batch_path)).json()["orders"][0]["parcels"] == saved
    assert (
        await session.scalar(
            select(Parcel.handed_over_by_account_id).where(Parcel.id == UUID(first))
        )
        == account.id
    )
    active = (await client.get(ORDERS, params={"state": "batched"})).json()["items"]
    assert active[0]["handed_over_count"] == 2
    assert active[0]["batch_id"] == batch["id"]
    assert (await client.get(ORDERS, params={"state": "sent"})).json()["items"] == []
    assert (
        await client.delete(
            f"{batch_path}/orders/{order.id}", params={"revision": revision + 1}
        )
    ).json()["detail"] == "ORDER_ALREADY_HANDED_OVER"

    closed = await client.post(handover, json={"parcel_ids": [first, third]})
    assert closed.json()["is_complete"] is True
    assert closed.json()["batch_closed"] is True
    assert closed.json()["batch_revision"] == revision + 2
    assert (await client.get(ORDERS, params={"state": "batched"})).json()["items"] == []
    assert (await client.get(BATCHES)).json()["items"] == []
    assert (await client.get(batch_path)).json()["is_open"] is False
    sent = (await client.get(ORDERS, params={"state": "sent"})).json()["items"]
    assert sent[0]["handed_over_count"] == sent[0]["parcel_count"] == 3
    assert sent[0]["batch_number"] == batch["number"] == 1
    assert sent[0]["route_changed"] is False
    assert [box["point_id"] for box in sent[0]["parcels"]] == [str(point.id)] * 3

    for _ in range(2):
        cancelled = await client.post(
            "/api/v1/orders/cancellations",
            headers={"Authorization": f"Bearer {key}"},
            json={"external_order_id": order.external_order_id},
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "CANCELLED"
    current = (await client.get(batch_path)).json()
    assert current["revision"] == revision + 3
    assert current["orders"] == []
    assert (await client.get(ORDERS, params={"state": "sent"})).json()["items"] == []
    assert (
        await session.scalar(
            select(func.count(Parcel.handed_over_at)).where(Parcel.order_id == order.id)
        )
        == 3
    )


async def test_same_order_cannot_enter_two_batches_concurrently_f10(
    session: AsyncSession,
) -> None:
    session_factory = async_sessionmaker(session.bind, expire_on_commit=False)
    key = uuid4().hex
    shop = Shop(
        name="Concurrent batch fixture", access_enabled=True, integration_key_hash=key
    )
    session.add(shop)
    point = await seed_pickup_point(session)
    order = await prepared_order(session, shop, point, [2700])
    shop_id, order_id, point_id, carrier_id = (
        shop.id,
        order.id,
        point.id,
        point.carrier_id,
    )
    await session.commit()

    async def attach() -> UUID | None:
        async with session_factory() as writer:
            try:
                return (
                    await BatchService(writer).create_batch(
                        shop_id, CreateBatch(order_ids=[order_id])
                    )
                ).id
            except OrderAlreadyInBatch:
                return None

    try:
        outcomes = await asyncio.wait_for(
            asyncio.gather(attach(), attach()), timeout=10
        )
        (winner,) = [batch_id for batch_id in outcomes if batch_id is not None]
        assert (
            await session.scalar(
                select(ShopOrder.current_batch_id).where(ShopOrder.id == order_id)
            )
            == winner
        )
        assert (
            await session.scalar(
                select(func.count()).select_from(Batch).where(Batch.shop_id == shop_id)
            )
            == 1
        )
    finally:
        await session.execute(delete(Parcel).where(Parcel.order_id == order_id))
        await session.execute(delete(ShopOrder).where(ShopOrder.id == order_id))
        await session.execute(delete(Batch).where(Batch.shop_id == shop_id))
        await session.execute(delete(Shop).where(Shop.id == shop_id))
        await session.execute(delete(PickupPoint).where(PickupPoint.id == point_id))
        await session.execute(delete(Carrier).where(Carrier.id == carrier_id))
        await session.commit()


async def test_sent_orders_keep_batch_and_agreed_route_f34(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    staff_password_hash: str,
) -> None:
    client = transactional_client
    account, shop, _ = await seed_staff(session, uuid4().hex, staff_password_hash)
    point = await seed_pickup_point(session)
    other = await seed_pickup_point(session)
    shipped = await prepared_order(session, shop, point, [1200])
    waiting = await prepared_order(session, shop, point, [800])
    assert (await sign_in(client, account)).status_code == 204
    older = (await client.post(BATCHES, json={"order_ids": [str(waiting.id)]})).json()
    # Both requests share the test transaction, so now() would give equal dates.
    await session.execute(
        update(Batch)
        .where(Batch.id == UUID(older["id"]))
        .values(created_at=func.now() - timedelta(hours=1))
    )
    batch = (await client.post(BATCHES, json={"order_ids": [str(shipped.id)]})).json()
    assert (older["number"], batch["number"]) == (1, 2)
    box = batch["orders"][0]["parcels"][0]
    session.add(
        RouteLock(
            shop_id=shop.id,
            order_id=shipped.id,
            batch_id=UUID(batch["id"]),
            author_id=account.id,
            packing_revision=0,
            assignments=[
                {
                    "parcel_id": box["id"],
                    "number": 1,
                    "point_id": str(other.id),
                    "point_address": "Agreed point",
                    "carrier_code": "meest",
                    "service_code": "standard",
                    "category": "S",
                    "price_kop": 4500,
                    "days": 2,
                }
            ],
        )
    )
    await session.flush()

    handed = await client.post(
        f"{ORDERS}/{shipped.id}/handover", json={"parcel_ids": [box["id"]]}
    )
    assert handed.json()["batch_closed"] is True
    sent = (await client.get(ORDERS, params={"state": "sent"})).json()["items"]
    assert len(sent) == 1
    assert sent[0]["batch_id"] == batch["id"]
    assert sent[0]["batch_number"] == 2
    assert sent[0]["route_changed"] is True
    assert sent[0]["parcels"][0] | {"handed_over_at": None} == {
        "id": box["id"],
        "number": 1,
        "weight_g": 1200,
        "length_mm": None,
        "width_mm": None,
        "height_mm": None,
        "handed_over_at": None,
        "point_id": str(other.id),
        "point_address": "Agreed point",
        "carrier_code": "meest",
        "price_kop": 4500,
        "days": 2,
    }
    listed = (await client.get(BATCHES)).json()["items"]
    assert [(item["id"], item["number"]) for item in listed] == [(older["id"], 1)]


async def test_removing_the_last_waiting_order_closes_a_shipped_batch_f34(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    staff_password_hash: str,
) -> None:
    client = transactional_client
    account, shop, _ = await seed_staff(session, uuid4().hex, staff_password_hash)
    point = await seed_pickup_point(session)
    shipped = await prepared_order(session, shop, point, [1200])
    waiting = await prepared_order(session, shop, point, [800])
    assert (await sign_in(client, account)).status_code == 204
    batch = (
        await client.post(
            BATCHES, json={"order_ids": [str(shipped.id), str(waiting.id)]}
        )
    ).json()
    path = f"{BATCHES}/{batch['id']}"
    box = next(
        order["parcels"][0]["id"]
        for order in batch["orders"]
        if order["order_id"] == str(shipped.id)
    )
    handed = await client.post(
        f"{ORDERS}/{shipped.id}/handover", json={"parcel_ids": [box]}
    )
    assert handed.json()["batch_closed"] is False

    removed = await client.delete(
        f"{path}/orders/{waiting.id}",
        params={"revision": handed.json()["batch_revision"]},
    )
    assert removed.status_code == 200
    assert removed.json()["is_open"] is False
    assert (await client.get(BATCHES)).json()["items"] == []
    late = await client.post(
        f"{path}/orders",
        json={"revision": removed.json()["revision"], "order_ids": [str(waiting.id)]},
    )
    assert late.json()["detail"] == "BATCH_CLOSED"
