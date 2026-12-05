# Parcel Routing MVP walkthrough

## Local demo prerequisites

Use a separate PostgreSQL/PostGIS database and synthetic data. The three points
below have fictional addresses, limits, and coordinates. The simulator issues
training numbers and has no connection to carrier accounts.

From the repository in WSL, start an isolated database:

~~~bash
docker run --rm -d --name parcel-routing-mvp-demo \
  -p 127.0.0.1:55433:5432 \
  -e POSTGRES_USER=mvp_demo -e POSTGRES_PASSWORD=mvp-demo-local \
  -e POSTGRES_DB=mvp_demo postgis/postgis:17-3.5
~~~

Set the following environment values in the application terminals. All example
credentials are local fixtures. Generate the contact encryption key once and
reuse it for the duration of the demonstration.

~~~bash
export APP_CONFIG__DB__URL=postgresql+psycopg://mvp_demo:mvp-demo-local@127.0.0.1:55433/mvp_demo
export APP_CONFIG__ORDER_SECRET_KEY="$(uv run --locked python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
export APP_CONFIG__CABINET_COOKIE_SECURE=false
export APP_CONFIG__WIDGET_ORIGINS='{"2d4edf96-19ea-4ef1-88a2-9b747ca4b273":"http://127.0.0.1:8001"}'
export DEMO_STORE__SHOP_ID=2d4edf96-19ea-4ef1-88a2-9b747ca4b273
export DEMO_STORE__SHOP_KEY=synthetic-partner-key
export DEMO_STORE__DELIVERY_PAYER=STORE
export DEMO_STORE__PARCEL_ROUTING_ORIGIN=http://127.0.0.1:8000
export PARCEL_ROUTING_DEMO_MANAGER_PASSWORD=local-demo-manager-password
export CARRIER_SIMULATOR__DATABASE_PATH=/tmp/parcel-routing-mvp-demo-simulator.sqlite
export CARRIER_SIMULATOR__SHOP_KEYS='{"2d4edf96-19ea-4ef1-88a2-9b747ca4b273":"synthetic-carrier-key"}'
export CARRIER_SIMULATOR__UKRPOSHTA_BEARER=synthetic-ukrposhta-bearer
export SHIPMENT_SANDBOX__URL=http://127.0.0.1:8002
export SHIPMENT_SANDBOX__SHOP_KEYS="$CARRIER_SIMULATOR__SHOP_KEYS"
export SHIPMENT_SANDBOX__UKRPOSHTA_BEARER="$CARRIER_SIMULATOR__UKRPOSHTA_BEARER"
~~~

Apply the migrations and seed the demo. Seeding may be repeated with the same
configuration and refuses conflicting existing shops or accounts.

~~~bash
uv run --locked alembic upgrade head
uv run --locked python -m parcel_routing.demo_seed --synthetic
~~~

Start each app in its own terminal. Then open the [storefront][store],
[widget demo][widget], or [cabinet][cabinet].

~~~bash
uv run --locked uvicorn parcel_routing.main:app --host 127.0.0.1 --port 8000
uv run --locked uvicorn parcel_routing.demo_store.main:app --host 127.0.0.1 --port 8001
uv run --locked uvicorn parcel_routing.carrier_simulator.main:create_app --factory --host 127.0.0.1 --port 8002
~~~

[store]: http://127.0.0.1:8001/
[widget]: http://127.0.0.1:8001/demo
[cabinet]: http://127.0.0.1:8000/cabinet

## Buyer and store checkout

**Preconditions.** The store and Parcel Routing run on separate origins. The
store's configured payer is STORE. The catalog contains the three fixture
points below. Use a made-up contact name and phone such as "Олена Демо" and
+380000000001.

| Purchase | Initial point | Allow alternatives | Prepared boxes later |
| --- | --- | --- | --- |
| First | А · Нова пошта №44 | Yes | 1.2 kg and 1.5 kg, both 20 × 15 × 10 cm |
| Second | Б · Meest №82 | No | 7 kg, 40 × 25 × 20 cm |
| Third | В · Укрпошта №33027 | No | 1.1 kg, 20 × 15 × 10 cm |

1. Open the public widget demo and select a point. Expect to see the selection
   without creating a purchase in the cabinet (F28).
2. On the storefront, add a book. Enter the sample contact and verify that the
   submit button stays disabled until a point is selected (F04).
3. Select point А, enable alternative proposals, and submit. The page says the
   store pays for delivery. Record the visible order number. Reload and check
   that the receipt is still shown (F05, F06).
4. Repeat checkout for points Б and В. Leave the alternative checkbox cleared.
   Each submission creates a distinct purchase. Leave all three orders active
   for the manager scenario.
5. Open the cabinet, sign in as demo-manager, and open «Інтеграція» to find the
   widget and the server documentation. In «Замовлення» → «Нові», match the
   three storefront order numbers and points. All three are paid by the shop.
   Open the first order's contact and check that it matches checkout (F01,
   F06, F29, F32).
6. For a separate cancellation check, create a fourth purchase. Cancel it from
   the storefront and refresh «Нові». Only the three active purchases remain.
   Reload the storefront to check the cancellation receipt. A cancellation
   replay is expected to preserve the cancellation (F34).

**Verification status.** Passed in the browser with the synthetic catalog.
The public demo returned a selection. Three active orders and one cancelled
order were submitted through the embedded widget. The receipt survived a
reload, the cabinet displayed the configured payer and contact, and its
new-order queue excluded the cancelled purchase. Invalid sign-in showed an
error and the valid session opened the integration instructions. The full
checkout was repeated after the refactor with both the CUSTOMER default and
the configured STORE payer. The cabinet showed the expected payer.

## Manager preparation and planning

**Preconditions.** Complete the three active checkouts above. Stay signed in as
the demo shop manager. The learning tariff fixture uses 30 UAH for handover to
А, 0 UAH to Б, and 20 UAH to В. The synthetic distance from А to Б is 743 m,
which exercises the 1 km fallback for Meest.

1. For each order in «Нові», choose «Взяти в підготовку», add the boxes from the
   table, and save the measurements. Reload, open «Підготовка», and verify the
   saved weights and dimensions (F07).
2. In «Партії», create a batch and select all three orders. The batch contains
   three whole orders and four boxes. Refresh and verify the membership. A
   separate repacking check can return an order to «Підготовка» from the batch,
   save the changed boxes, and add it back as a whole (F10, F24).
3. Calculate with «Найдешевше». The current plan costs the shop 300 UAH. Review
   the trial for the first order. Moving both of its boxes to Б costs the shop
   280 UAH for the whole batch. The buyer still pays zero, and the two-day
   delivery time does not change. Closing the trial leaves point А in the
   current plan (F11, F12, F15–F22).
4. Reopen the trial, record the customer's approval for Б, and calculate again.
   Point Б is now used for both boxes of the first order, with a total shop cost
   of 280 UAH. Save a plan version, reload the cabinet, and reopen the version.
   It retains all four box measurements, tariffs, points and the total (F13,
   F24–F26).
5. Lock the routes of the first and third orders. Recalculate if prompted by a
   changed revision. The locked routes stay fixed and the batch still contains
   the second order (F23).
6. Open the learning waybill preview and confirm registration for the first
   and third orders. The preview shows two of three orders locked. Check that
   Meest and Ukrposhta issue training numbers for the selected orders. The
   second order remains without a waybill. Repeat the action and compare the
   tracking numbers and statuses (F37).
7. Confirm the handover of the first order's first box. The order remains in
   «У партіях» with progress 1 of 2 and the recalculation uses only its second
   box. Confirm the second handover. The order moves to «Відправлені» with 2 of 2.
   Reload and confirm that the history and plan version remain readable (F40).
8. For F14, add a separate order to a separate batch. Open the trial and
   expand **Інші доступні пункти**. Select **Покупець вимагає лише цей пункт**
   on a priced alternative. Both strategies honor that point. Reload to check
   that the selected point remains mandatory.
9. Sign out and check that the cabinet displays the login form before opening
   order or batch data again (F01).

**Verification status.** API regressions passed for batch membership and
revision conflicts, repacking, cross-shop access, cancellation, and handover.
The synthetic catalog and planner service produced 300 UAH for the current
plan and 280 UAH for both the trial and approved plan. In the browser an order
without measurements was refused, the preview preserved the 300 UAH plan,
and the approved 280 UAH version survived reload. Two of three orders
received Meest and Ukrposhta waybills and their numbers survived a retry.
Removing a route with an issued waybill was refused. Partial and full
handover were visible in the working queue and sent history, respectively.
These checks were repeated after the refactor. The browser also verified
that a second tab could not overwrite revised packing or confirm a stale
plan, that a box exceeding the point limits prevented confirmation, and
that a named mandatory point persisted after reload.


## Requirement verification

The final suite passed 151 tests on a separate PostgreSQL 17/PostGIS 3.5
test database migrated to Alembic head 9f80e57ac341. Ruff, JavaScript syntax,
schema comparison, and the wheel build passed. The pre-refactor HTTP contract
was preserved across 23 paths. The named-point selection adds optional fields
to the existing F14 request and trial response.

| Requirements | Observed behavior |
| --- | --- |
| F01, F32 | Browser sign-in, invalid credential feedback, and logout. API tests check the 24-hour session, membership, and shop isolation. |
| F04–F06, F28–F29, F34 | Browser widget, draft selection from a separate origin, demo purchase, private contact view, setup instructions, and cancellation. API tests check expiration, repeated events, and forged browser payer values. |
| F07, F10 | Browser preparation, measured boxes, stale packing protection, readiness feedback, and return from a batch. API tests check concurrent attachment and rollback. |
| F11–F14 | Browser trial shows a point 743 m away, separate split and single-point results, and a recorded mandatory point. Service and API tests cover radius boundaries, missing tariffs, protected prices, and approval renewal after repacking. |
| F15–F22 | Browser shows measured packages, simulated tariffs, delivery terms, fees, totals, the independent baseline, both strategies, and reasons for an incomplete plan. Planner tests verify numerical comparisons and buyer price protection. |
| F23–F26 | Browser route locks, stale revision feedback, immutable plan versions, and retry. API tests verify full allocation, explicit acknowledgement of incomplete coverage, cancellation history, and shop isolation. |
| F37, F40 | Browser waybill preview, grouped issue, the same numbers after reload and retry, and partial and complete handover. Simulator and API tests cover all three training adapters and recovery after a lost response. |

![Approved delivery plan with a total of 280 UAH](browser-mvp-plan.jpg)

![Two issued training waybills](browser-mvp-waybills.jpg)

Stop the three app processes and the named demo database container when done:

~~~bash
docker stop parcel-routing-mvp-demo
~~~
