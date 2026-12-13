# Parcel Routing

Delivery planning for small online shops that ship through several carriers
(Nova Poshta, Meest, Ukrposhta). The buyer picks a pickup point in a widget on
the shop's checkout page. The shop's manager packs the order, groups orders
into batches, and gets a delivery plan that keeps the total cost of the batch
as low as possible.

The service is a FastAPI application with PostgreSQL/PostGIS, a checkout
widget, and a React manager cabinet. A demo bookstore, a carrier simulator,
and the demo setup scripts live in [`demo/`](demo/README.md); they are not
part of the product.

![Manager cabinet board](docs/screenshots/cabinet-board.jpg)

## How it works

1. **Checkout.** The shop embeds the widget. The buyer picks a pickup point and
   may allow the shop to suggest another one. The shop's server sends the
   order with its packing list through the partner API.

   ![Bookstore checkout with the delivery widget](docs/screenshots/store-widget.jpg)

2. **Packing.** The order appears in **Нові**. The manager sees what to pack,
   records the weight of each box, and optionally its size, typed in or taken
   from a saved box template.

   ![Packing dialog](docs/screenshots/cabinet-packing.jpg)

3. **Batch.** Ready orders are dragged into **У партії**. The cabinet shows
   the delivery price of the batch and the saving against the points the buyers
   chose. Delivery costs include carrier tariffs and a one-time handover fee
   per carrier used.

   ![Batch page](docs/screenshots/cabinet-batch.jpg)

4. **Best option.** **Найкращий варіант** checks every order whose buyer
   allowed alternatives and shows cheaper or replacement points in place, in
   the batch and on the board, as dashed cards marked unconfirmed. The plan
   changes only after the manager records the buyer's consent on the card;
   an order moved to another point keeps a «Пункт змінено» mark. Locked
   routes, agreed orders, and refusals are skipped.

   ![Suggestions for a batch](docs/screenshots/cabinet-suggestions.jpg)

5. **Shipping.** The manager confirms the plan, locks routes, issues test
   waybills through the carrier simulator, and marks boxes handed over to the
   carrier. Fully handed-over orders move to **Відправлені**, with their boxes,
   points and batch; a batch closes once every box is handed over.

   ![Open batches](docs/screenshots/cabinet-batches.jpg)

Shops apply for a connection on the landing page. After approval, the owner
creates an API key in the cabinet under **Інтеграція**.

![Landing page](docs/screenshots/landing.jpg)

## Run with Docker

Create `.env`:

```bash
cp .env.example .env
```

Add these lines to `.env`. The shop ID and key are arbitrary values for the
synthetic bookstore.

```bash
APP_CONFIG__ORDER_SECRET_KEY=<output of: openssl rand -base64 32 | tr '+/' '-_'>
DEMO_STORE__SHOP_ID=2d4edf96-19ea-4ef1-88a2-9b747ca4b273
DEMO_STORE__SHOP_KEY=synthetic-partner-key
PARCEL_ROUTING_DEMO_SEED_SYNTHETIC=1
PARCEL_ROUTING_DEMO_MANAGER_PASSWORD=<choose a password>
```

Start everything:

```bash
docker compose --profile demo up -d --build
```

| Address | What it is |
| --- | --- |
| http://127.0.0.1:8000/ | Landing page with the widget |
| http://127.0.0.1:8000/cabinet | Manager cabinet, login `demo-manager` |
| http://127.0.0.1:8000/docs/ | Integration documentation |
| http://127.0.0.1:8000/api/docs | Swagger UI |
| http://127.0.0.1:8001/ | Demo bookstore |
| http://127.0.0.1:8002/docs | Carrier simulator API |

Open the pages through `127.0.0.1`, not `localhost`, so the widget origin
matches the shop settings. The [MVP walkthrough](docs/mvp-scenarios.md) goes
through the full scenario step by step.

## Documentation

- [Partner API](docs/partner-api.md): widget, order submission, cancellation
- [Cabinet API](docs/cabinet-api.md): sign-in, queues, packing
- [Batches API](docs/batches-api.md): batches, plans, suggestions, handover
- [Cost comparison](docs/plan-cost-comparison.md): how a reassignment is priced
- [Carrier simulator](docs/carrier-simulator.md): test waybills

## Code layout

| Path | Contents |
| --- | --- |
| `backend/src/parcel_routing/modules/orders` | Orders, packing, batches, plans, waybills, handover |
| `backend/src/parcel_routing/modules/planning` | Route choice and tariff grids |
| `backend/src/parcel_routing/modules/catalog` | Carriers, pickup points, spatial search |
| `backend/src/parcel_routing/modules/auth` | Staff sessions, shop access, partner keys |
| `backend/src/parcel_routing/modules/partner_applications` | Connection requests and shop activation |
| `frontend/` | React manager cabinet |
| `docs/` | Integration documentation (VitePress) |
| `demo/` | Demo bookstore, carrier simulator, demo setup (not the product) |
| `backend/` | FastAPI service: `src/`, `tests/`, `migrations/` |
| `backend/tools/` | Maintenance commands outside the service package (DelEngine import) |
