import asyncio
from copy import deepcopy
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr

from parcel_routing_demo.carrier_simulator.config import SimulatorSettings
from parcel_routing_demo.carrier_simulator.main import create_app

SHOP_A = UUID("c82f4fb0-e7f3-4a0c-8821-dbd5662e3c26")
SHOP_B = UUID("6ebf94c6-575c-49ef-a765-aa267103879d")
KEY_A = "local-shop-a"
KEY_B = "local-shop-b"
BEARER = "local-ecom-bearer"
OPERATION = "X-Sandbox-Operation-Id"
BASE = "http://test-simulator"
pytestmark = pytest.mark.anyio


@pytest.fixture
def config(tmp_path):
    return SimulatorSettings(
        database_path=tmp_path / "simulator.sqlite3",
        shop_keys={SHOP_A: SecretStr(KEY_A), SHOP_B: SecretStr(KEY_B)},
        ukrposhta_bearer=SecretStr(BEARER),
    )


PLACE = {"weight": 1.2}
NOVA = {
    "apiKey": KEY_A,
    "modelName": "InternetDocument",
    "calledMethod": "save",
    "methodProperties": {
        "Sender": "sender",
        "SenderAddress": "sending-branch",
        "Recipient": "recipient",
        "RecipientAddress": "receiving-branch",
        "PayerType": "Sender",
        "PaymentMethod": "NonCash",
        "ServiceType": "WarehouseWarehouse",
        "Weight": 2.4,
        "SeatsAmount": 2,
        "OptionsSeat": [PLACE, PLACE],
    },
}
UKR = {
    "sender": {"uuid": "377573e5-0a19-4480-b815-434a9dbe75b5"},
    "recipient": {"uuid": "aeb52f3a-6b33-4697-aca7-3b7e3c654004"},
    "type": "STANDARD",
    "paidByRecipient": False,
    "parcels": [{"weight": 1200}, {"weight": 1200}],
}
PARTY = {"name": "Synthetic party", "phone": "380000000000", "branchID": "fixture"}
MEEST = {
    "contractID": "7b48277c-3b0d-4627-95bf-ec82d8ffe774",
    "receiverPay": False,
    "payType": "noncash",
    "sender": PARTY,
    "receiver": PARTY,
    "placesItems": [
        {
            "placeWeight": 1.2,
            "placeVolume": 0.001,
            "length": 10,
            "width": 10,
            "height": 10,
        },
    ]
    * 2,
}


@pytest.mark.parametrize(
    ("carrier", "path", "body", "headers", "status", "prefix"),
    [
        ("novaposhta", "/v2.0/json/", NOVA, {}, 200, "TEST-NP-"),
        (
            "ukrposhta",
            "/ecom/0.0.1/shipments?token=local-shop-a",
            UKR,
            {"Authorization": f"Bearer {BEARER}"},
            201,
            "TEST-UP-",
        ),
        ("meest", "/v3.0/openAPI/parcel", MEEST, {"token": KEY_A}, 200, "TEST-ME-"),
    ],
)
async def test_each_carrier_saves_one_number_for_a_repeated_request(
    config, carrier, path, body, headers, status, prefix
):
    operation_id = str(uuid4())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(create_app(config)), base_url=BASE
    ) as client:
        response, retry = await asyncio.gather(
            *(
                client.post(
                    path, json=body, headers=headers | {OPERATION: operation_id}
                )
                for _ in range(2)
            )
        )
        assert response.status_code == retry.status_code == status, response.text
        assert response.json() == retry.json()
        if carrier == "novaposhta":
            number = response.json()["data"][0]["IntDocNumber"]
        elif carrier == "ukrposhta":
            number = response.json()["barcode"]
        else:
            number = response.json()["result"]["barCode"]
        assert number.startswith(prefix)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(create_app(config)), base_url=BASE
    ) as restarted:
        url = f"/sandbox/operations/{carrier}/{operation_id}"
        recovered = await restarted.get(
            url, headers={"Authorization": f"Bearer {KEY_A}"}
        )
        assert recovered.json() == {"tracking_number": number}
        other_shop = await restarted.get(
            url, headers={"Authorization": f"Bearer {KEY_B}"}
        )
        assert other_shop.status_code == 404
        assert other_shop.json() == {"detail": "OPERATION_NOT_FOUND"}


async def test_invalid_and_modified_requests_do_not_replace_the_waybill(config):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(create_app(config)), base_url=BASE
    ) as client:
        headers = {OPERATION: str(uuid4())}
        invalid = await client.post(
            "/v2.0/json/", json=NOVA | {"modelName": "unsupported"}, headers=headers
        )
        assert invalid.status_code == 422
        denied = await client.post(
            "/v2.0/json/", json=NOVA | {"apiKey": "wrong"}, headers=headers
        )
        assert denied.status_code == 401
        issued = await client.post("/v2.0/json/", json=NOVA, headers=headers)
        assert issued.status_code == 200
        changed = deepcopy(NOVA)
        changed["methodProperties"]["PayerType"] = "Recipient"
        conflict = await client.post("/v2.0/json/", json=changed, headers=headers)
        assert conflict.status_code == 409
        retry = await client.post("/v2.0/json/", json=NOVA, headers=headers)
        assert retry.json() == issued.json()
