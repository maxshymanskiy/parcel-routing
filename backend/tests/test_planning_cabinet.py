from uuid import uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession
from test_batches import BATCHES, ORDERS, prepared_order
from test_batches import staff_password_hash as staff_password_hash
from test_cabinet import seed_staff, sign_in
from test_planning import carrier, point

pytestmark = pytest.mark.anyio


async def setup_batch(
    client: httpx.AsyncClient,
    session: AsyncSession,
    password_hash: str,
    *,
    key: str | None = None,
):
    account, shop, _ = await seed_staff(session, key or uuid4().hex, password_hash)
    np = await carrier(session, "novaposhta")
    meest = await carrier(session, "meest")
    first_point = await point(session, np, 0)
    second_point = await point(session, meest, 0.003)
    first = await prepared_order(session, shop, first_point, [800, 1200])
    first.allow_alternatives = True
    second = await prepared_order(session, shop, second_point, [6000])
    await session.flush()
    assert (await sign_in(client, account)).status_code == 204
    created = await client.post(
        BATCHES, json={"order_ids": [str(first.id), str(second.id)]}
    )
    assert created.status_code == 201, created.text
    return created.json(), first, second, first_point, second_point, shop, account


async def calculate(
    client: httpx.AsyncClient, path: str, revision: int, *, order_id: str | None = None
):
    response = await client.post(
        f"{path}/calculate", json={"revision": revision, "order_id": order_id}
    )
    assert response.status_code == 200, response.text
    return response.json()


def request_for(snapshot: dict) -> dict:
    return {key: snapshot[key] for key in ("revision", "token")}


def planned_order(snapshot: dict, order_id: str) -> dict:
    return next(
        order for order in snapshot["plan"]["orders"] if order["order_id"] == order_id
    )


@pytest.mark.parametrize("kind", ["approved", "required"])
async def test_trial_decisions_and_stale_previews_f12_f13_f14_f24(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    staff_password_hash: str,
    kind: str,
) -> None:
    client = transactional_client
    batch, first, second, initial, alternative, _, _ = await setup_batch(
        client, session, staff_password_hash
    )
    path = f"{BATCHES}/{batch['id']}"
    first_id, second_id = str(first.id), str(second.id)
    initial_id, alternative_id = str(initial.id), str(alternative.id)
    revision = batch["revision"]
    initial_plan = await calculate(client, path, revision)
    assert initial_plan["plan"]["totals"]["store_total_kop"] == 21_000
    assert initial_plan["map_points"] == []
    assert initial_plan["initial_tariffs_kop"][first_id] == sum(
        box["price_kop"] for box in planned_order(initial_plan, first_id)["assignments"]
    )
    trial = await calculate(client, path, revision, order_id=first_id)
    map_points = {item["id"]: item for item in trial["map_points"]}
    assert set(map_points) == {initial_id, alternative_id}
    assert map_points[initial_id]["longitude"] == pytest.approx(26.25)
    assert map_points[initial_id]["latitude"] == pytest.approx(50.62)
    assert map_points[alternative_id]["latitude"] == pytest.approx(50.623)
    assert trial["initial_tariffs_kop"] == {}
    assert trial["plan"]["trial"]["best_single_point"]["store_delta_kop"] == -2_000
    assert trial["plan"]["trial"]["best_single_point"]["customer_kop"] == 0
    assert {
        item["point_id"] for item in planned_order(trial, first_id)["assignments"]
    } == {initial_id}
    assert (
        planned_order(trial, second_id)["assignments"]
        == planned_order(initial_plan, second_id)["assignments"]
    )
    assert await calculate(client, path, revision) == initial_plan

    endpoint = f"{path}/orders/{first_id}/decisions"
    declined = await client.post(
        endpoint, json={**request_for(trial), "kind": "declined"}
    )
    assert declined.status_code == 200 and declined.json() == {"revision": revision}
    assert await calculate(client, path, revision) == initial_plan

    changed = await client.patch(
        path, json={"revision": revision, "strategy": "FASTEST"}
    )
    assert changed.status_code == 200
    revision = changed.json()["revision"]
    approve = {"kind": kind, "choice": "best_single_point"}
    stale = await client.post(endpoint, json={**request_for(trial), **approve})
    assert (
        stale.status_code == 409 and stale.json()["detail"] == "BATCH_REVISION_CONFLICT"
    )
    stale_token = await client.post(
        endpoint, json={"revision": revision, "token": trial["token"], **approve}
    )
    assert stale_token.status_code == 409

    current_trial = await calculate(client, path, revision, order_id=first_id)
    approved = await client.post(
        endpoint, json={**request_for(current_trial), **approve}
    )
    assert approved.status_code == 200, approved.text
    assert approved.json() == {"revision": revision + 1}
    renewed = await calculate(client, path, revision + 1)
    assert renewed["initial_tariffs_kop"] == initial_plan["initial_tariffs_kop"]
    order = planned_order(renewed, first_id)
    assert {item["point_id"] for item in order["assignments"]} == {alternative_id}
    assert {item["point_id"] for item in order["offers"]} == (
        {alternative_id} if kind == "required" else {initial_id, alternative_id}
    )
    assert renewed["plan"]["totals"]["store_total_kop"] == 19_000


async def test_route_lock_partial_handover_and_plan_history_f23_f25_f26_f32_f34_f40(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    staff_password_hash: str,
) -> None:
    client = transactional_client
    key = uuid4().hex
    batch, first, second, _, _, _, account = await setup_batch(
        client, session, staff_password_hash, key=key
    )
    outsider, _, _ = await seed_staff(session, uuid4().hex, staff_password_hash)
    path = f"{BATCHES}/{batch['id']}"
    first_id, second_id = str(first.id), str(second.id)
    old = await calculate(client, path, batch["revision"])
    lock_path = f"{path}/orders/{first_id}/route-lock"
    locked = await client.post(lock_path, json=request_for(old))
    assert locked.status_code == 200, locked.text
    revision = locked.json()["revision"]
    new = await calculate(client, path, revision)
    new_first = planned_order(new, first_id)
    assert new["locked_order_ids"] == [first_id]
    assert new_first["assignments"] == planned_order(old, first_id)["assignments"]
    assert (await client.post(lock_path, json=request_for(new))).status_code == 409
    blocked = await client.delete(
        f"{path}/orders/{first_id}", params={"revision": revision}
    )
    assert blocked.status_code == 409 and blocked.json()["detail"] == "ORDER_LOCKED"
    blocked = await client.post(
        f"{ORDERS}/{first_id}/preparation",
        json={"batch_id": batch["id"], "batch_revision": revision},
    )
    assert blocked.status_code == 409 and blocked.json()["detail"] == "ORDER_LOCKED"

    versions = f"{path}/plan-versions"
    stale = await client.post(versions, json=request_for(old))
    assert stale.status_code == 409
    saved = await client.post(versions, json=request_for(new))
    assert saved.status_code == 200, saved.text
    frozen = saved.json()
    version_path = f"{versions}/{frozen['id']}"
    assert frozen["plan"] == new["plan"]
    assert frozen["cancelled_order_ids"] == []
    assert (await client.post(versions, json=request_for(new))).json() == frozen
    assert [item["id"] for item in (await client.get(versions)).json()] == [
        frozen["id"]
    ]

    assert (await sign_in(client, outsider)).status_code == 204
    assert (await client.get(versions)).status_code == 404
    assert (await client.get(version_path)).status_code == 404
    assert (
        await client.post(f"{path}/calculate", json={"revision": revision})
    ).status_code == 404
    assert (await client.post(lock_path, json=request_for(new))).status_code == 404
    assert (await sign_in(client, account)).status_code == 204

    marked = await client.post(
        f"{ORDERS}/{first_id}/handover",
        json={"parcel_ids": [new_first["assignments"][0]["parcel_id"]]},
    )
    assert marked.status_code == 200, marked.text
    assert (
        marked.json()["handed_over_count"] == 1
        and marked.json()["is_complete"] is False
    )
    after_handover = marked.json()["batch_revision"]
    remaining = await calculate(client, path, after_handover)
    assert (
        planned_order(remaining, first_id)["assignments"]
        == new_first["assignments"][1:]
    )
    assert (
        planned_order(remaining, second_id)["assignments"]
        == planned_order(new, second_id)["assignments"]
    )
    blocked = await client.delete(lock_path, params={"revision": after_handover})
    assert blocked.status_code == 409 and blocked.json()["detail"] == "PLAN_CONFLICT"

    cancelled = await client.post(
        "/api/v1/orders/cancellations",
        headers={"Authorization": f"Bearer {key}"},
        json={"external_order_id": second.external_order_id},
    )
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "CANCELLED"
    historical = await client.get(version_path)
    assert historical.status_code == 200
    assert historical.json() == {**frozen, "cancelled_order_ids": [second_id]}
    assert (
        await client.post(versions, json=request_for(new))
    ).json() == historical.json()
    current = await calculate(client, path, after_handover + 1)
    assert [order["order_id"] for order in current["plan"]["orders"]] == [first_id]


async def test_confirmation_blocks_incomplete_plans_and_requires_cover_ack_f22_f25(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    staff_password_hash: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = transactional_client
    batch, _, second, _, _, shop, _ = await setup_batch(
        client, session, staff_password_hash
    )
    path = f"{BATCHES}/{batch['id']}"
    revision = batch["revision"]

    from parcel_routing.core.config import settings

    monkeypatch.setitem(settings.shop_handover_kop, shop.id, {"novaposhta": 3000})
    incomplete = await calculate(client, path, revision)
    assert incomplete["plan"]["totals"]["complete"] is False
    assert incomplete["initial_tariffs_kop"][str(second.id)] is None
    failed = await client.post(
        f"{path}/plan-versions",
        json={**request_for(incomplete), "acknowledge_coverage": True},
    )
    assert failed.status_code == 409 and failed.json()["detail"] == "INCOMPLETE_PLAN"
    assert (await client.get(f"{path}/plan-versions")).json() == []

    monkeypatch.setitem(
        settings.shop_handover_kop,
        shop.id,
        {"novaposhta": 3000, "meest": 0, "unpriced": 0},
    )
    covered = await calculate(client, path, revision)
    assert covered["plan"]["totals"]["complete"] is True
    assert [item["code"] for item in covered["plan"]["coverage_warnings"]] == [
        "NO_TARIFF_DATA"
    ]
    needs_ack = await client.post(f"{path}/plan-versions", json=request_for(covered))
    assert (
        needs_ack.status_code == 409
        and needs_ack.json()["detail"] == "COVERAGE_ACKNOWLEDGEMENT_REQUIRED"
    )
    confirmed = await client.post(
        f"{path}/plan-versions",
        json={**request_for(covered), "acknowledge_coverage": True},
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["plan"] == covered["plan"]


async def test_changed_split_needs_fresh_approval_after_repacking_f07_f13(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    staff_password_hash: str,
) -> None:
    client = transactional_client
    batch, first, _, initial, alternative, _, _ = await setup_batch(
        client, session, staff_password_hash
    )
    path = f"{BATCHES}/{batch['id']}"
    order_id = str(first.id)
    decisions = f"{path}/orders/{order_id}/decisions"
    trial = await calculate(client, path, batch["revision"], order_id=order_id)
    split = trial["plan"]["trial"]["best_split"]
    assert {item["point_id"] for item in split["assignments"]} == {
        str(initial.id),
        str(alternative.id),
    }

    approved = await client.post(
        decisions,
        json={**request_for(trial), "kind": "approved", "choice": "best_split"},
    )
    assert approved.status_code == 200, approved.text
    revision = approved.json()["revision"]
    current = await calculate(client, path, revision)
    assert planned_order(current, order_id)["assignments"] == split["assignments"]

    detached = await client.post(
        f"{ORDERS}/{order_id}/preparation",
        json={"batch_id": batch["id"], "batch_revision": revision},
    )
    assert detached.status_code == 200, detached.text
    packed = await client.put(
        f"{ORDERS}/{order_id}/parcels",
        json={
            "packing_revision": detached.json()["packing_revision"],
            "parcels": [{"weight_g": 1600}],
        },
    )
    assert packed.status_code == 200, packed.text
    new_box_id = packed.json()["parcels"][0]["id"]
    assert new_box_id not in {item["parcel_id"] for item in split["assignments"]}
    attached = await client.post(
        f"{path}/orders", json={"revision": revision + 1, "order_ids": [order_id]}
    )
    assert attached.status_code == 200, attached.text
    revision = attached.json()["revision"]

    stale_route = await calculate(client, path, revision)
    order = planned_order(stale_route, order_id)
    assert not stale_route["plan"]["totals"]["complete"]
    assert order["assignments"] == []
    assert any(issue["code"] == "DECISION_REQUIRES_REVIEW" for issue in order["issues"])
    refused = await client.post(f"{path}/plan-versions", json=request_for(stale_route))
    assert refused.status_code == 409 and refused.json()["detail"] == "INCOMPLETE_PLAN"

    renewed_trial = await calculate(client, path, revision, order_id=order_id)
    replacement = renewed_trial["plan"]["trial"]["best_single_point"]
    assert renewed_trial["plan"]["trial"]["current"]["assignments"] == []
    assert replacement["store_delta_kop"] is None
    assert [item["parcel_id"] for item in replacement["assignments"]] == [new_box_id]
    approved = await client.post(
        decisions,
        json={
            **request_for(renewed_trial),
            "kind": "approved",
            "choice": "best_single_point",
        },
    )
    assert approved.status_code == 200, approved.text
    fresh = await calculate(client, path, approved.json()["revision"])
    assert fresh["plan"]["totals"]["complete"]
    assert [
        item["parcel_id"] for item in planned_order(fresh, order_id)["assignments"]
    ] == [new_box_id]


@pytest.mark.parametrize("kind", ["approved", "required"])
async def test_record_named_nonbest_pickup_point_f13_f14(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    staff_password_hash: str,
    kind: str,
) -> None:
    client = transactional_client
    batch, first, second, initial, alternative, _, account = await setup_batch(
        client, session, staff_password_hash
    )
    other_account, other_shop, _ = await seed_staff(
        session, uuid4().hex, staff_password_hash
    )
    operator = await carrier(session, "ukrposhta")
    named_point = await point(session, operator, 0.004)
    unoffered_point = await point(session, operator, 0.007)
    foreign_point = await point(session, operator, 0.02)
    await prepared_order(session, other_shop, foreign_point, [800])

    path = f"{BATCHES}/{batch['id']}"
    first_id = str(first.id)
    initial_id, alternative_id, named_id = map(
        str, (initial.id, alternative.id, named_point.id)
    )
    trial = await calculate(client, path, batch["revision"], order_id=first_id)
    trial_result = trial["plan"]["trial"]
    offers = trial_result["single_point_options"]
    assert [item["point_id"] for item in offers] == [
        alternative_id,
        initial_id,
        named_id,
    ]
    assert trial_result["best_single_point"] == {
        name: value for name, value in offers[0].items() if name != "point_id"
    }
    assert [
        {assignment["point_id"] for assignment in item["assignments"]}
        for item in offers
    ] == [{alternative_id}, {initial_id}, {named_id}]

    decisions = f"{path}/orders/{first_id}/decisions"
    payload = {**request_for(trial), "kind": kind, "choice": "best_single_point"}
    with_split = await client.post(
        decisions,
        json={
            **payload,
            "kind": "approved",
            "choice": "best_split",
            "point_id": named_id,
        },
    )
    assert with_split.status_code == 422
    assert (await sign_in(client, other_account)).status_code == 204
    assert (
        await client.post(decisions, json={**payload, "point_id": named_id})
    ).status_code == 404
    assert (await sign_in(client, account)).status_code == 204

    for hidden_id in (uuid4(), unoffered_point.id, foreign_point.id):
        refused = await client.post(
            decisions, json={**payload, "point_id": str(hidden_id)}
        )
        assert refused.status_code == 409
        assert refused.json()["detail"] == "PLAN_CONFLICT"

    recorded = await client.post(decisions, json={**payload, "point_id": named_id})
    assert recorded.status_code == 200, recorded.text
    revision = recorded.json()["revision"]
    assert revision == batch["revision"] + 1
    plan = await calculate(client, path, revision)
    updated = planned_order(plan, first_id)
    allowed_ids = {assignment["point_id"] for assignment in updated["offers"]}
    chosen_ids = {assignment["point_id"] for assignment in updated["assignments"]}
    if kind == "required":
        assert allowed_ids == chosen_ids == {named_id}
        review = await calculate(client, path, revision, order_id=first_id)
        assert review["plan"]["trial"]["single_point_options"] == []
        assert (
            review["plan"]["trial"]["issues"][0]["code"] == "ALTERNATIVES_NOT_ALLOWED"
        )
    else:
        assert allowed_ids == {initial_id, named_id}
        assert chosen_ids == {initial_id}
    assert (
        planned_order(plan, str(second.id))["assignments"]
        == planned_order(trial, str(second.id))["assignments"]
    )


async def test_named_approval_cannot_raise_reviewed_buyer_charge_f14_f19(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    staff_password_hash: str,
) -> None:
    client = transactional_client
    batch, first, _, initial, alternative, _, _ = await setup_batch(
        client, session, staff_password_hash
    )
    first.delivery_payer = "CUSTOMER"
    await session.flush()
    path = f"{BATCHES}/{batch['id']}"
    trial = await calculate(client, path, batch["revision"], order_id=str(first.id))
    offered = trial["plan"]["trial"]["single_point_options"]
    assert [(option["point_id"], option["customer_kop"]) for option in offered] == [
        (str(initial.id), 8_000)
    ]
    refused = await client.post(
        f"{path}/orders/{first.id}/decisions",
        json={
            **request_for(trial),
            "kind": "required",
            "choice": "best_single_point",
            "point_id": str(alternative.id),
        },
    )
    assert refused.status_code == 409
    assert refused.json()["detail"] == "PLAN_CONFLICT"


async def test_batch_suggestions_wait_for_buyer_consent_f12_f13_f20(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    staff_password_hash: str,
) -> None:
    client = transactional_client
    batch, first, second, initial, alternative, _, _ = await setup_batch(
        client, session, staff_password_hash
    )
    path = f"{BATCHES}/{batch['id']}"
    first_id, second_id = str(first.id), str(second.id)
    revision = batch["revision"]
    before = await calculate(client, path, revision)
    assert before["initial_totals"] == before["plan"]["totals"]

    response = await client.post(f"{path}/suggestions", json={"revision": revision})
    assert response.status_code == 200, response.text
    page = response.json()
    assert page["checked_count"] == 1
    assert page["skipped"] == [
        {
            "order_id": second_id,
            "external_order_id": second.external_order_id,
            "reason": "NOT_ALLOWED",
        }
    ]
    (suggestion,) = page["items"]
    assert suggestion["order_id"] == first_id
    assert suggestion["choice"] == "best_single_point"
    assert suggestion["reason"] == "SAVING"
    assert suggestion["store_saving_kop"] == 2_000
    assert suggestion["customer_saving_kop"] == 0
    assert {item["point_id"] for item in suggestion["proposed"]["assignments"]} == {
        str(alternative.id)
    }
    assert await calculate(client, path, revision) == before

    declined = await client.post(
        f"{path}/orders/{first_id}/decisions",
        json={"revision": revision, "token": suggestion["token"], "kind": "declined"},
    )
    assert declined.status_code == 200, declined.text
    refused = await client.post(f"{path}/suggestions", json={"revision": revision})
    assert refused.json()["items"] == []
    assert "DECLINED" in {item["reason"] for item in refused.json()["skipped"]}

    approved = await client.post(
        f"{path}/orders/{first_id}/decisions",
        json={
            "revision": revision,
            "token": suggestion["token"],
            "kind": "approved",
            "choice": suggestion["choice"],
        },
    )
    assert approved.status_code == 200, approved.text
    after = await calculate(client, path, revision + 1)
    assert after["plan"]["totals"]["store_total_kop"] == 19_000
    assert after["initial_totals"]["store_total_kop"] == 21_000

    again = await client.post(f"{path}/suggestions", json={"revision": revision + 1})
    assert again.json()["items"] == []
    assert {item["reason"] for item in again.json()["skipped"]} == {
        "DECIDED",
        "NOT_ALLOWED",
    }

    listed = (await client.get(BATCHES)).json()["items"]
    summary = next(item for item in listed if item["id"] == batch["id"])
    assert summary | {"created_at": None} == {
        "id": batch["id"],
        "number": 1,
        "strategy": "MIN_COST",
        "revision": revision + 1,
        "created_at": None,
        "order_count": 2,
        "locked_count": 0,
        "parcel_count": 3,
        "handed_over_count": 0,
    }
    stale = await client.post(f"{path}/suggestions", json={"revision": revision})
    assert stale.status_code == 409
