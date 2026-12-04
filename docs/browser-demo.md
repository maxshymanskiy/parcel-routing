# Browser checkout demonstration

The bookstore and Parcel Routing are separate ASGI applications. The bookstore
uses the same embedded widget and partner endpoints available to other shops.
Checkout simulates a purchase. Its server forwards the delivery information,
and the manager reads the result in the Parcel Routing cabinet.

## Run locally

1. Set up PostgreSQL/PostGIS and apply the migrations as described in the
   [project README](../README.md#run-in-wsl). Import the
   [Rivne catalog](delengine-import.md#import-and-verify). Set the contact
   encryption key from the [partner API setup](partner-api.md#submit-an-order).
2. Use the same enabled shop UUID in `DEMO_STORE__SHOP_ID` and in the keys of
   `APP_CONFIG__WIDGET_ORIGINS`. Set `DEMO_STORE__SHOP_KEY` to that shop's
   private server key. The allowed origin must match the address of the
   bookstore, including its port. Put these entries in the gitignored `.env`:

   ```dotenv
   APP_CONFIG__WIDGET_ORIGINS={"<shop-uuid>":"http://127.0.0.1:8001"}
   DEMO_STORE__SHOP_ID=<shop-uuid>
   DEMO_STORE__SHOP_KEY=<private-server-key>
   DEMO_STORE__PARCEL_ROUTING_ORIGIN=http://127.0.0.1:8000
   APP_CONFIG__CABINET_COOKIE_SECURE=false
   ```

   The bookstore server assigns the delivery payer. Its default is CUSTOMER;
   set DEMO_STORE__DELIVERY_PAYER=STORE for a shop-paid demonstration.
   Checkout ignores any payer parameter sent by the browser.

   The cookie setting applies to local HTTP. The default requires HTTPS.
   The demonstration uses Rivne by default. For a different catalog, set
   `DEMO_STORE__CITY_KATOTTG` to its KATOTTG code.
3. Prepare an active staff account for the shop using the
   [cabinet setup](cabinet-api.md#sign-in-and-sign-out).
4. Start each process in its own terminal:

   ```bash
   uv run --locked uvicorn parcel_routing.main:app --host 127.0.0.1 --port 8000
   uv run --locked uvicorn parcel_routing.demo_store.main:app --host 127.0.0.1 --port 8001
   ```

Open the bookstore at `http://127.0.0.1:8001/` and the cabinet at
`http://127.0.0.1:8000/cabinet`. Add a book, enter sample contact details, and
select a pickup point in the iframe. The bookstore reads `delivery_id` through
`postMessage` and uses its server key only in the backend forwarding call.
After checkout, sign in to the cabinet and match the order number and pickup
address. Cancel from the bookstore and refresh the cabinet queue to check
that the order has left it.
