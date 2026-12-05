import json
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr

from parcel_routing.modules.orders.shipments.adapter import (
    CarrierSandbox,
    IssuedWaybill,
    MissingWaybill,
    RejectedWaybill,
    SandboxShipment,
    ShipmentParcel,
    UnknownWaybill,
)
from parcel_routing.modules.orders.shipments.sandbox_protocol import (
    MEEST_PATH,
    NOVA_POSHTA_PATH,
    OPERATION_HEADER,
    UKRPOSHTA_PATH,
    CarrierCode,
)

KEY_A = SecretStr("local-shop-a")
BEARER = SecretStr("local-ecom-bearer")

pytestmark = pytest.mark.anyio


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
async def test_each_carrier_serializes_its_multi_parcel_request(
    carrier: CarrierCode, path: str, prefix: str
) -> None:
    requests: list[httpx.Request] = []
    number = prefix + "CONTRACT-FIXTURE"

    def capture(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        match carrier:
            case "novaposhta":
                return httpx.Response(
                    200, json={"success": True, "data": [{"IntDocNumber": number}]}
                )
            case "ukrposhta":
                return httpx.Response(201, json={"barcode": number})
            case "meest":
                return httpx.Response(
                    200, json={"status": "OK", "result": {"barCode": number}}
                )

    shipment = example_shipment(carrier)
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(capture), base_url="http://local-simulator"
    ) as client:
        sandbox = CarrierSandbox(client, KEY_A, BEARER)
        issued = await sandbox.register(shipment)
        assert isinstance(issued, IssuedWaybill)
        assert issued.tracking_number.startswith(prefix)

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


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (b"<html>Not found</html>", UnknownWaybill("INVALID_SANDBOX_RESPONSE")),
        (b'{"detail":"Not Found"}', UnknownWaybill("INVALID_SANDBOX_RESPONSE")),
        (b'{"detail":"OPERATION_NOT_FOUND"}', MissingWaybill()),
    ],
)
async def test_only_sandbox_operation_not_found_allows_a_retry_f37(
    body, expected
) -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(404, content=body))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://sandbox"
    ) as client:
        assert (
            await CarrierSandbox(client, KEY_A, BEARER).reconcile("meest", uuid4())
            == expected
        )


async def test_meest_requires_dimensions_before_the_request() -> None:
    def unexpected_request(_request):
        pytest.fail("The carrier must not receive an invalid shipment")

    shipment = example_shipment("meest", parcels=(ShipmentParcel(weight_g=1000),))
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(unexpected_request), base_url="http://sandbox"
    ) as client:
        assert await CarrierSandbox(client, KEY_A, BEARER).register(
            shipment
        ) == RejectedWaybill("MEEST_DIMENSIONS_REQUIRED")
