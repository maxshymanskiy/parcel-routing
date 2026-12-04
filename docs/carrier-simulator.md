# Test waybills (F37)

Run the simulator as a separate process. It keeps issued test numbers in a
local SQLite file and accepts synthetic credentials. It uses no credentials or
contact data from the partner order API and makes no external HTTP requests.

```bash
export CARRIER_SIMULATOR__DATABASE_PATH=/tmp/parcel-routing-carriers.sqlite3
export CARRIER_SIMULATOR__SHOP_KEYS='{"c82f4fb0-e7f3-4a0c-8821-dbd5662e3c26":"local-shop-a"}'
export CARRIER_SIMULATOR__UKRPOSHTA_BEARER=local-ecom
uv run --locked uvicorn parcel_routing.carrier_simulator.main:create_app \
  --factory --host 127.0.0.1 --port 8002 --no-access-log
```

Supply one synthetic key per shop UUID. Reuse the SQLite file when restarting.
The access log is disabled because eCom sends the local shop key in the query.

## Carrier formats

| Simulator operation | Authentication | Boxes and result |
| --- | --- | --- |
| Nova Poshta API 2.0, `POST /v2.0/json/`, `InternetDocument.save` | `apiKey` in JSON | `OptionsSeat` uses kg and cm. The test number is in `data[0].IntDocNumber`. |
| Ukrposhta eCom 0.0.1, `POST /ecom/0.0.1/shipments` | eCom bearer in `Authorization`, shop key in query parameter `token` | `parcels` use whole grams and cm. The test number is `barcode`. |
| Meest OpenAPI 3.0, `POST /v3.0/openAPI/parcel` | `token` header | `placesItems` use kg, volume in m³, and whole cm. The test number is `result.barCode`. |

The adapter maps sender/customer delivery payment to the corresponding carrier
field. It groups boxes handed to it in one operation when they share a carrier,
destination and service. Ukrposhta and Meest lengths round up to the next
whole centimeter where needed. Meest needs all three dimensions to calculate
volume. The demo uses branch-origin delivery and prearranged test parties.
The Ukrposhta demo maps each point code to a deterministic synthetic recipient
UUID. Elsewhere the simulator accepts the local catalog reference as its test
point code. Production point codes and account references use carrier
directories and the shop's carrier contract.

Reference formats as checked on 05 December 2026.

- Nova Poshta publishes its API 2.0 JSON URL in its [integration guide](https://novaposhta.ua/for-business/cooperation/integration/). The [method page](https://developers.novaposhta.ua/view/model/a90d323c-8512-11ec-8ced-005056b2dbe1/method/a965630e-8512-11ec-8ced-005056b2dbe1) returned 403 during this work. Treat the local JSON subset as the simulator contract.
- Ukrposhta documents eCom authorization and multi-parcel creation in sections 1 and 4.1 of the [09 March 2026 guide](https://dev.ukrposhta.ua/uploads/API_documentation_09032026_eng.pdf#page=56).
- Meest publishes the method and field schemas in its [Ukrainian OpenAPI 3.0 JSON](https://wiki.meest-group.com/api/files/openAPI_ua.json?v=27451).

## Reconciliation

The creation request includes the local `X-Sandbox-Operation-Id` UUID.
SQLite stores a number once per shop, carrier and operation ID. Repeating the
same request returns its number. A different request under that operation ID
returns 409. This prevents a retry from overwriting an earlier result. Numbers
are visibly marked `TEST-`.

Use `GET /sandbox/operations/{carrier_code}/{operation_id}` with the shop
key as Bearer to recover a result after a timeout. This endpoint belongs
to the simulator. It returns 404 when no number was committed in that account.

Run `uv run --locked pytest -q tests/test_carrier_simulator.py`. The tests cover
all three carriers, failed credentials and invalid fields, concurrent replay,
shop isolation and recovery from a lost HTTP response after reopening SQLite.
