# Parcel Routing MVP walkthrough

## Local demo prerequisites

Use a separate PostgreSQL/PostGIS database and synthetic data. The three points
below have fictional addresses, limits, and coordinates. The simulator issues
training numbers and has no connection to carrier accounts.

If the product checkout has no `.env`, copy `.env.example` to `.env`.
From the repository in WSL, start an isolated database:

~~~bash
docker run --rm -d --name parcel-routing-mvp-demo \
  -p 127.0.0.1:55433:5432 \
  -e POSTGRES_USER=mvp_demo -e POSTGRES_PASSWORD=mvp-demo-local \
  -e POSTGRES_DB=mvp_demo postgis/postgis:17-3.5
~~~

Keep the independent `parcel-routing-demo` checkout beside the product.
Override its location with `PARCEL_ROUTING_DEMO_CONTEXT` if needed. Set the
following values from the product checkout. The credentials are synthetic and
local. Reuse the generated contact encryption key for the demonstration.

~~~bash
export APP_CONFIG__DB__URL=postgresql+psycopg://mvp_demo:mvp-demo-local@127.0.0.1:55433/mvp_demo
export APP_CONFIG__ORDER_SECRET_KEY="$(uv run --directory backend --locked python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
export DEMO_STORE__SHOP_ID=2d4edf96-19ea-4ef1-88a2-9b747ca4b273
export DEMO_STORE__SHOP_KEY=synthetic-partner-key
export PARCEL_ROUTING_DEMO_MANAGER_PASSWORD=local-demo-manager-password
export PARCEL_ROUTING_DEMO_SEED_SYNTHETIC=1
docker compose -p parcel-routing-mvp-demo up --build --wait demo
~~~

The setup container migrates the database and creates the synthetic bookstore,
manager, and catalog on first launch. Compose starts the API, bookstore, and
sandbox as separate containers. Open the [storefront][store],
[widget demo][widget], or [cabinet][cabinet]. Use `demo-manager` to sign in.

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
   widget and the server documentation. On «Дошка», in «Нові», match the
   three storefront order numbers and points. All three are paid by the shop.
   Open the first order's contact and check that it matches checkout (F01,
   F06, F29, F32). The order panel lists the books from the cart with their
   quantities (F04, F07).
6. For a separate cancellation check, create a fourth purchase. Cancel it from
   the storefront and refresh «Нові». Only the three active purchases remain.
   Reload the storefront to check the cancellation receipt. A cancellation
   replay is expected to preserve the cancellation (F34).

## Manager preparation and planning

**Preconditions.** Complete the three active checkouts above. Stay signed in as
the demo shop manager. The learning tariff fixture uses 30 UAH for handover to
А, 0 UAH to Б, and 20 UAH to В. The synthetic distance from А to Б is 743 m,
which exercises the 1 km fallback for Meest.

1. On «Дошка», choose «Пакувати» on each new order, add the boxes from the
   table, and save. Reload and reopen «Виміри» to verify the saved weights and
   dimensions (F07).
2. In «Партії», choose «Нова партія» and select all three orders. The batch
   contains three whole orders and four boxes. Refresh and verify the
   membership. For a repacking check, use «На підготовку», change the boxes,
   and add the order back (F10, F24).
3. With the «Найдешевше» strategy the current plan costs the shop 300 UAH. Open
   «Пункти на карті» for the first order. Moving both of its boxes to Б costs
   the shop 280 UAH for the whole batch. The buyer still pays zero, and the
   two-day delivery time does not change. Closing the dialog leaves point А in
   the plan (F11, F12, F15–F22).
4. Reopen the dialog and record «Покупець погодився» for Б. Both boxes of the
   first order now use Б, with a total shop cost of 280 UAH. Choose
   «Підтвердити план», reload, and reopen it in «Історія планів». It retains the
   box measurements, tariffs, points and total (F13, F24–F26).
5. Choose «Зафіксувати» for the first and third orders. The locked routes stay
   fixed and the batch still contains the second order (F23).
6. On «Накладні», select the first and third orders and choose «Оформити тестові
   накладні». Meest and Ukrposhta issue training numbers. The second order has
   no waybill. Reload and check that the numbers and statuses are unchanged
   (F37).
7. Use «Передати перевізнику» for the first box of the first order. The order
   stays in the batch with progress 1 of 2. Hand over the second box. The order
   moves to «Відправлені» (F40).
8. For F14, add a separate order to a separate batch, open «Пункти на карті» and
   choose «Обрав лише цей пункт» on a priced alternative. Both strategies honor
   that point, also after a reload.
9. Sign out and check that the cabinet asks for a login again (F01).

Stop the demonstration containers and disposable database when done.

~~~bash
docker compose -p parcel-routing-mvp-demo --profile demo down
docker stop parcel-routing-mvp-demo
~~~
