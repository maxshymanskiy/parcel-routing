import asyncio
import json
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from pydantic import SecretStr

from parcel_routing.carrier_simulator.config import SimulatorSettings
from parcel_routing.carrier_simulator.main import create_app
from parcel_routing.modules.orders.shipments.adapter import (
    CarrierSandbox,
    IssuedWaybill,
    MissingWaybill,
    RejectedWaybill,
    SandboxShipment,
    ShipmentParcel,
    UnknownWaybill,
)
from parcel_routing.shared.carrier_protocol import (
    MEEST_PATH,
    NOVA_POSHTA_PATH,
    OPERATION_HEADER,
    UKRPOSHTA_PATH,
    CarrierCode,
)

SHOP_A = UUID("c82f4fb0-e7f3-4a0c-8821-dbd5662e3c26")
SHOP_B = UUID("6ebf94c6-575c-49ef-a765-aa267103879d")
KEY_A = SecretStr("local-shop-a")
KEY_B = SecretStr("local-shop-b")
BEARER = SecretStr("local-ecom-bearer")

pytestmark = pytest.mark.anyio


@pytest.fixture
def config(tmp_path: Path) -> SimulatorSettings:
    return SimulatorSettings(
        database_path=tmp_path / "carrier-simulator.sqlite3",
        shop_keys={SHOP_A: KEY_A, SHOP_B: KEY_B},
        ukrposhta_bearer=BEARER,
    )


def example_shipment(carrier: CarrierCode, **fields) -> SandboxShipment:
    return SandboxShipment(
        operation_id=uuid4(),
        carrier_code=carrier,
        point_code="synthetic-destination",
        point_type="branch",
        customer_pays=True,
        parcels=(
            ShipmentParcel(weight_g=2700, length_mm=251, width_mm=220, height_mm=90),
            ShipmentParcel(weight_g=900, length_mm=90, width_mm=70, height_mm=30),
        ),
    ).model_copy(update=fields)


@pytest.mark.parametrize(
    ("carrier", "path", "prefix"),
    [
        ("novaposhta", NOVA_POSHTA_PATH, "TEST-NP-"),
        ("ukrposhta", UKRPOSHTA_PATH, "TEST-UP-"),
        ("meest", MEEST_PATH, "TEST-ME-"),
    ],
)
async def test_each_carrier_creates_a_multi_parcel_waybill(
    config: SimulatorSettings, carrier: CarrierCode, path: str, prefix: str
) -> None:
    simulator = httpx.ASGITransport(app=create_app(config))
    requests: list[httpx.Request] = []

    async def capture(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return await simulator.handle_async_request(request)

    shipment = example_shipment(carrier)
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(capture), base_url="http://local-simulator"
    ) as client:
        sandbox = CarrierSandbox(client, KEY_A, BEARER)
        issued = await sandbox.register(shipment)
        assert isinstance(issued, IssuedWaybill)
        assert issued.tracking_number.startswith(prefix)
        assert await sandbox.register(shipment) == issued
        assert await sandbox.reconcile(carrier, shipment.operation_id) == issued
        unauthenticated = CarrierSandbox(client, SecretStr("wrong-key"), BEARER)
        assert await unauthenticated.register(shipment) == RejectedWaybill(
            "INVALID_TEST_CREDENTIALS"
        )

    post = requests[0]
    assert post.url.path == path
    assert post.headers[OPERATION_HEADER] == str(shipment.operation_id)
    data = json.loads(post.content)
    match carrier:
        case "novaposhta":
            assert data["apiKey"] == KEY_A.get_secret_value()
            assert data["modelName"] == "InternetDocument"
            assert data["calledMethod"] == "save"
            properties = data["methodProperties"]
            assert properties["PayerType"] == "Recipient"
            assert properties["SeatsAmount"] == 2
            assert properties["Weight"] == 3.6
            first, second = properties["OptionsSeat"]
            assert first["volumetricLength"] == 25.1
            assert second["weight"] == 0.9
        case "ukrposhta":
            assert (
                post.headers["Authorization"] == "Bearer " + BEARER.get_secret_value()
            )
            assert post.url.params["token"] == KEY_A.get_secret_value()
            assert data["paidByRecipient"] is True
            first, second = data["parcels"]
            assert first["length"] == 26
            assert second["weight"] == 900
        case "meest":
            assert post.headers["token"] == KEY_A.get_secret_value()
            assert data["receiverPay"] is True
            first, second = data["placesItems"]
            assert first["length"] == 26
            assert first["placeVolume"] == pytest.approx(0.0049698)
            assert second["placeWeight"] == 0.9


async def test_lost_response_reconciles_to_same_waybill_after_restart(
    config: SimulatorSettings,
) -> None:
    simulator = httpx.ASGITransport(app=create_app(config))
    shipment = example_shipment("novaposhta")
    other = example_shipment("ukrposhta")
    captured_number = None

    async def drop_response(request: httpx.Request) -> httpx.Response:
        nonlocal captured_number
        response = await simulator.handle_async_request(request)
        if request.url.path == NOVA_POSHTA_PATH:
            payload = json.loads(await response.aread())
            captured_number = payload["data"][0]["IntDocNumber"]
            await response.aclose()
            raise httpx.ReadTimeout("Synthetic response loss after commit")
        return response

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(drop_response), base_url="http://local-simulator"
    ) as client:
        sandbox = CarrierSandbox(client, KEY_A, BEARER)
        results = await asyncio.gather(
            sandbox.register(shipment), sandbox.register(other)
        )
        assert results[0] == UnknownWaybill("SANDBOX_UNAVAILABLE")
        assert isinstance(results[1], IssuedWaybill)

    restarted = httpx.ASGITransport(app=create_app(config))
    async with httpx.AsyncClient(
        transport=restarted, base_url="http://local-simulator"
    ) as client:
        sandbox = CarrierSandbox(client, KEY_A, BEARER)
        first = await sandbox.reconcile(shipment.carrier_code, shipment.operation_id)
        assert first == IssuedWaybill(captured_number)
        assert await sandbox.register(shipment) == first
        assert (
            await sandbox.reconcile(other.carrier_code, other.operation_id)
            == results[1]
        )


async def test_concurrent_retries_use_one_number_and_shop_scope(
    config: SimulatorSettings,
) -> None:
    shipment = example_shipment("novaposhta")
    simulator = httpx.ASGITransport(app=create_app(config))
    async with httpx.AsyncClient(
        transport=simulator, base_url="http://local-simulator"
    ) as client:
        sandbox_a = CarrierSandbox(client, KEY_A, BEARER)
        sandbox_b = CarrierSandbox(client, KEY_B, BEARER)
        first, retry = await asyncio.gather(
            sandbox_a.register(shipment), sandbox_a.register(shipment)
        )
        assert isinstance(first, IssuedWaybill)
        assert retry == first
        assert (
            await sandbox_b.reconcile("novaposhta", shipment.operation_id)
            == MissingWaybill()
        )
        other_shop = await sandbox_b.register(shipment)
        assert isinstance(other_shop, IssuedWaybill) and other_shop != first
        changed = shipment.model_copy(update={"customer_pays": False})
        assert await sandbox_a.register(changed) == RejectedWaybill(
            "OPERATION_ID_CONFLICT"
        )
        assert await sandbox_a.reconcile("novaposhta", shipment.operation_id) == first


async def test_invalid_fields_and_missing_dimensions_issue_no_number(
    config: SimulatorSettings,
) -> None:
    simulator = httpx.ASGITransport(app=create_app(config))
    shipment = example_shipment("meest", parcels=(ShipmentParcel(weight_g=1000),))
    async with httpx.AsyncClient(
        transport=simulator, base_url="http://local-simulator"
    ) as client:
        sandbox = CarrierSandbox(client, KEY_A, BEARER)
        assert await sandbox.register(shipment) == RejectedWaybill(
            "MEEST_DIMENSIONS_REQUIRED"
        )
        bad_body = await client.post(
            NOVA_POSHTA_PATH,
            json={"apiKey": KEY_A.get_secret_value(), "modelName": "Unsupported"},
            headers={OPERATION_HEADER: str(shipment.operation_id)},
        )
        assert bad_body.status_code == 422
        assert bad_body.json() == {"detail": "INVALID_FIELDS"}
        assert (
            await sandbox.reconcile("meest", shipment.operation_id) == MissingWaybill()
        )
        assert (
            await sandbox.reconcile("novaposhta", shipment.operation_id)
            == MissingWaybill()
        )
