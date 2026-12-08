import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi_users.password import PasswordHelper
from pydantic import SecretStr
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from test_cabinet import PASSWORD, seed_staff, sign_in

from parcel_routing.models import (
    Batch,
    Carrier,
    Parcel,
    PickupPoint,
    Shop,
    ShopMember,
    ShopOrder,
    StaffAccount,
)
from parcel_routing.modules.orders.plans.models import RouteLock
from parcel_routing.modules.orders.service import OrderService
from parcel_routing.modules.orders.shipments.adapter import CarrierSandbox
from parcel_routing.modules.orders.shipments.models import ShipmentRegistration
from parcel_routing.modules.orders.shipments.repository import (
    has_blocking_registrations,
)
from parcel_routing.modules.orders.shipments.sandbox_protocol import (
    MEEST_PATH,
    NOVA_POSHTA_PATH,
    OPERATION_HEADER,
    RECONCILIATION_PATH,
)
from parcel_routing.modules.orders.shipments.schemas import (
    RegisterShipments,
    RegistrationPage,
)
from parcel_routing.modules.orders.shipments.service import ShipmentService
from parcel_routing.modules.planning.schemas import Assignment

pytestmark = pytest.mark.anyio
BASE = "/api/v1/cabinet/batches"


@pytest.fixture(scope="module")
def password_hash() -> str:
    return PasswordHelper().hash(PASSWORD)


async def add_order(
    session: AsyncSession,
    *,
    batch: Batch,
    author_id: UUID,
    carrier_code: str,
    external_number: str,
    parcel_count: int,
    with_lock: bool = True,
) -> tuple[ShopOrder, RouteLock | None]:
    carrier = Carrier(adapter_code=carrier_code, delengine_company_id=uuid4())
    session.add(carrier)
    await session.flush()
    point = PickupPoint(
        carrier_id=carrier.id,
        source="shipment-fixture",
        external_id=str(uuid4()),
        city_katottg="UA00000000000000202",
        point_type="branch",
        address="Demo pickup point",
        active=True,
        snapshot_at=datetime.now(UTC),
    )
    session.add(point)
    await session.flush()

    order = ShopOrder(
        shop_id=batch.shop_id,
        delivery_id=uuid4(),
        initial_pickup_point_id=point.id,
        draft_expires_at=datetime.now(UTC) + timedelta(minutes=30),
        state="preparing",
        external_order_id=external_number,
        delivery_payer="STORE",
        allow_alternatives=True,
        contact_ciphertext=b"synthetic-test-value",
        submission_fingerprint=b"synthetic-test-value",
        packing_revision=1,
        current_batch_id=batch.id,
    )
    session.add(order)
    await session.flush()
    parcels = [
        Parcel(
            id=uuid4(),
            order_id=order.id,
            number=number,
            weight_g=2700,
            length_mm=300,
            width_mm=200,
            height_mm=100,
        )
        for number in range(1, parcel_count + 1)
    ]
    session.add_all(parcels)
    await session.flush()
    if not with_lock:
        return order, None

    lock = RouteLock(
        shop_id=batch.shop_id,
        order_id=order.id,
        batch_id=batch.id,
        author_id=author_id,
        packing_revision=order.packing_revision,
        assignments=[
            Assignment(
                parcel_id=parcel.id,
                number=parcel.number,
                point_id=point.id,
                point_address=point.address,
                carrier_code=carrier_code,
                service_code={
                    "novaposhta": "NP-BRANCH",
                    "meest": "MEEST-BRANCH",
                    "ukrposhta": "UP-BRANCH",
                }[carrier_code],
                category="Demo small box",
                price_kop=6500,
                days=2,
                weight_g=parcel.weight_g,
                length_mm=parcel.length_mm,
                width_mm=parcel.width_mm,
                height_mm=parcel.height_mm,
            ).model_dump(mode="json")
            for parcel in parcels
        ],
    )
    session.add(lock)
    await session.flush()
    return order, lock


async def test_partial_waybills_and_retry_f37(
    app: FastAPI,
    session: AsyncSession,
    transactional_client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    password_hash: str,
) -> None:
    from parcel_routing.dependencies import SessionDep
    from parcel_routing.modules.auth.dependencies import CabinetShopDep
    from parcel_routing.modules.orders.shipments.dependencies import (
        get_shipment_service,
    )

    partner_key = str(uuid4())
    account, shop, _ = await seed_staff(session, partner_key, password_hash)
    other, _, _ = await seed_staff(session, str(uuid4()), password_hash)
    batch = Batch(shop_id=shop.id, revision=4)
    session.add(batch)
    await session.flush()
    nova, nova_lock = await add_order(
        session,
        batch=batch,
        author_id=account.id,
        carrier_code="novaposhta",
        external_number="ORDER-1",
        parcel_count=2,
    )
    meest, meest_lock = await add_order(
        session,
        batch=batch,
        author_id=account.id,
        carrier_code="meest",
        external_number="ORDER-2",
        parcel_count=1,
    )
    unlocked, _ = await add_order(
        session,
        batch=batch,
        author_id=account.id,
        carrier_code="ukrposhta",
        external_number="ORDER-3",
        parcel_count=1,
        with_lock=False,
    )
    client = transactional_client
    url = f"{BASE}/{batch.id}/shipment-registrations"
    sandbox_key = SecretStr("synthetic-shop-key")
    bearer = SecretStr("synthetic-ecom")
    transmitted: list[str] = []
    stored_meest_number = "TEST-ME-RECOVERED"
    meest_operation = None

    async def lose_meest_response(request: httpx.Request) -> httpx.Response:
        nonlocal meest_operation
        if request.method == "GET":
            assert request.url.path == f"{RECONCILIATION_PATH}/meest/{meest_operation}"
            return httpx.Response(200, json={"tracking_number": stored_meest_number})
        transmitted.append(request.url.path)
        if request.url.path == MEEST_PATH:
            meest_operation = request.headers[OPERATION_HEADER]
            raise httpx.ReadTimeout(
                "Synthetic response loss after the sandbox recorded the operation"
            )
        assert request.url.path == NOVA_POSHTA_PATH
        return httpx.Response(
            200, json={"success": True, "data": [{"IntDocNumber": "TEST-NP-ISSUED"}]}
        )

    async def sandbox_service(shop_id: CabinetShopDep, session: SessionDep):
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lose_meest_response),
            base_url="http://local-sandbox",
        ) as http:
            yield ShipmentService(
                session, shop_id, CarrierSandbox(http, sandbox_key, bearer)
            )

    monkeypatch.setitem(app.dependency_overrides, get_shipment_service, sandbox_service)
    assert (await sign_in(client, account)).status_code == 204
    read = await client.get(url)
    assert read.status_code == 200, read.text
    initial = read.json()
    assert initial["locked_orders"] == 2 and initial["total_orders"] == 3
    assert initial["registrations"] == []
    assert {draft["order_id"] for draft in initial["drafts"]} == {
        str(nova.id),
        str(meest.id),
    }
    assert {
        draft["order_id"]: len(draft["parcel_ids"]) for draft in initial["drafts"]
    } == {
        str(nova.id): 2,
        str(meest.id): 1,
    }

    invalid = await client.post(
        url, json={"revision": 4, "order_ids": [str(nova.id), str(unlocked.id)]}
    )
    assert invalid.status_code == 409, invalid.text
    assert transmitted == []
    assert (
        await session.scalar(select(func.count()).select_from(ShipmentRegistration))
        == 0
    )

    stale = await client.post(url, json={"revision": 3, "order_ids": [str(nova.id)]})
    assert stale.status_code == 409, stale.text
    assert transmitted == []
    order_ids = [str(nova.id), str(meest.id)]
    issued = await client.post(url, json={"revision": 4, "order_ids": order_ids})
    assert issued.status_code == 200, issued.text
    result = {row["order_id"]: row for row in issued.json()["registrations"]}
    assert result[str(nova.id)]["status"] == "issued"
    assert len(result[str(nova.id)]["parcel_ids"]) == 2
    nova_number = result[str(nova.id)]["tracking_number"]
    assert nova_number.startswith("TEST-NP-")
    assert result[str(meest.id)]["status"] == "unknown"
    assert result[str(meest.id)]["tracking_number"] is None
    assert transmitted.count(MEEST_PATH) == 1 and len(transmitted) == 2
    assert await has_blocking_registrations(session, nova_lock.id)
    assert await has_blocking_registrations(session, meest_lock.id)

    assert (await sign_in(client, other)).status_code == 204
    assert (await client.get(url)).status_code == 404
    assert (
        await client.post(url, json={"revision": 4, "order_ids": order_ids})
    ).status_code == 404
    assert transmitted.count(MEEST_PATH) == 1 and len(transmitted) == 2

    # Cancel the second order before recovery. Its earlier HTTP result can still be read.
    cancelled = await client.post(
        "/api/v1/orders/cancellations",
        headers={"Authorization": f"Bearer {partner_key}"},
        json={"external_order_id": meest.external_order_id},
    )
    assert cancelled.status_code == 200, cancelled.text

    assert (await sign_in(client, account)).status_code == 204
    replayed = await client.post(url, json={"revision": 4, "order_ids": order_ids})
    assert replayed.status_code == 200, replayed.text
    replay = replayed.json()
    assert (replay["locked_orders"], replay["total_orders"]) == (1, 2)
    assert [draft["order_id"] for draft in replay["drafts"]] == [str(nova.id)]
    recovered = {row["order_id"]: row for row in replay["registrations"]}
    assert recovered[str(nova.id)]["tracking_number"] == nova_number
    assert recovered[str(meest.id)]["tracking_number"] == stored_meest_number
    assert recovered[str(meest.id)]["status"] == "issued"
    assert recovered[str(meest.id)]["order_external_id"] == "ORDER-2"
    assert len(transmitted) == 2
    assert (
        await session.scalar(select(func.count()).select_from(ShipmentRegistration))
        == 2
    )


async def test_one_active_claim_preserves_late_result_after_cancellation_f37(
    session: AsyncSession, password_hash: str
) -> None:
    from parcel_routing.core.security import hash_shop_key

    partner_key = uuid4().hex
    account, shop, _ = await seed_staff(session, partner_key, password_hash)
    batch = Batch(shop_id=shop.id, revision=2)
    session.add(batch)
    await session.flush()
    order, route_lock = await add_order(
        session,
        batch=batch,
        author_id=account.id,
        carrier_code="novaposhta",
        external_number="LATE-RESULT",
        parcel_count=1,
    )
    account_id, shop_id, batch_id, order_id, lock_id, point_id = (
        account.id,
        shop.id,
        batch.id,
        order.id,
        route_lock.id,
        order.initial_pickup_point_id,
    )
    carrier_id = await session.scalar(
        select(PickupPoint.carrier_id).where(PickupPoint.id == point_id)
    )
    await session.commit()
    session_factory = async_sessionmaker(session.bind, expire_on_commit=False)

    key = SecretStr("concurrent-test-shop-key")
    bearer = SecretStr("local-bearer")
    response_ready = asyncio.Event()
    return_response = asyncio.Event()
    posts = 0

    async def wait_for_response(request: httpx.Request) -> httpx.Response:
        nonlocal posts
        assert request.method == "POST" and request.url.path == NOVA_POSHTA_PATH
        posts += 1
        response_ready.set()
        await return_response.wait()
        return httpx.Response(
            200, json={"success": True, "data": [{"IntDocNumber": "TEST-NP-LATE"}]}
        )

    try:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(wait_for_response),
            base_url="http://local-sandbox",
        ) as http:
            sandbox = CarrierSandbox(http, key, bearer)
            registration = RegisterShipments(order_ids=[order_id], revision=2)

            async def register() -> RegistrationPage:
                async with session_factory() as writer:
                    return await ShipmentService(writer, shop_id, sandbox).register(
                        batch_id, registration
                    )

            first = asyncio.create_task(register())
            try:
                await asyncio.wait_for(response_ready.wait(), timeout=5)
                second = await asyncio.wait_for(register(), timeout=5)
                (pending,) = second.registrations
                assert pending.status == "pending" and posts == 1
                async with session_factory() as partner:
                    await OrderService(partner).cancel_order(
                        hash_shop_key(partner_key), "LATE-RESULT"
                    )
            finally:
                return_response.set()
                result = await asyncio.wait_for(first, timeout=5)

            assert result.locked_orders == result.total_orders == 0
            assert result.drafts == []
            (issued,) = result.registrations
            assert issued.status == "issued" and issued.id == pending.id
            assert issued.tracking_number.startswith("TEST-NP-")
            fetched = await register()
            assert fetched.registrations == result.registrations and posts == 1
    finally:
        await session.execute(
            delete(ShipmentRegistration).where(
                ShipmentRegistration.batch_id == batch_id
            )
        )
        await session.execute(delete(RouteLock).where(RouteLock.id == lock_id))
        await session.execute(delete(Parcel).where(Parcel.order_id == order_id))
        await session.execute(delete(ShopOrder).where(ShopOrder.id == order_id))
        await session.execute(delete(Batch).where(Batch.id == batch_id))
        await session.execute(delete(ShopMember).where(ShopMember.shop_id == shop_id))
        await session.execute(delete(StaffAccount).where(StaffAccount.id == account_id))
        await session.execute(delete(Shop).where(Shop.id == shop_id))
        await session.execute(delete(PickupPoint).where(PickupPoint.id == point_id))
        await session.execute(delete(Carrier).where(Carrier.id == carrier_id))
        await session.commit()


@pytest.mark.parametrize("change", [{"active": False}, {"point_type": "locker"}])
async def test_new_waybill_rechecks_the_locked_pickup_point_f23_f37(
    app: FastAPI,
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    password_hash: str,
    change: dict,
) -> None:
    from parcel_routing.dependencies import SessionDep
    from parcel_routing.modules.auth.dependencies import CabinetShopDep
    from parcel_routing.modules.orders.shipments.dependencies import (
        get_shipment_service,
    )

    account, shop, _ = await seed_staff(session, uuid4().hex, password_hash)
    batch = Batch(shop_id=shop.id, revision=2)
    session.add(batch)
    await session.flush()
    order, _ = await add_order(
        session,
        batch=batch,
        author_id=account.id,
        carrier_code="novaposhta",
        external_number="CHANGED-POINT",
        parcel_count=1,
    )
    point = await session.get(PickupPoint, order.initial_pickup_point_id)
    for field, value in change.items():
        setattr(point, field, value)
    await session.flush()

    def fail_on_http(_request: httpx.Request) -> httpx.Response:
        pytest.fail(
            "A changed pickup point must be reviewed before sending a new request"
        )

    async def sandbox_service(shop_id: CabinetShopDep, session: SessionDep):
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(fail_on_http), base_url="http://sandbox"
        ) as http:
            yield ShipmentService(
                session,
                shop_id,
                CarrierSandbox(http, SecretStr("key"), SecretStr("bearer")),
            )

    monkeypatch.setitem(app.dependency_overrides, get_shipment_service, sandbox_service)
    assert (await sign_in(transactional_client, account)).status_code == 204
    response = await transactional_client.post(
        f"{BASE}/{batch.id}/shipment-registrations",
        json={"revision": 2, "order_ids": [str(order.id)]},
    )
    assert response.status_code == 200, response.text
    (registration,) = response.json()["registrations"]
    assert (registration["status"], registration["error_code"]) == (
        "rejected",
        "PICKUP_POINT_UNAVAILABLE",
    )
