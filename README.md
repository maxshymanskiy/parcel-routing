# Parcel Routing

Delivery planning across several carriers for small online shops: a FastAPI service with PostgreSQL/PostGIS, a checkout widget and a React manager cabinet. The demo bookstore and carrier simulator live in the separate `parcel-routing-demo` checkout.

## Run locally

You need Python 3.14, `uv`, Node.js 22 and Docker with Compose.

```bash
cp .env.example .env
uv sync --locked
docker compose up -d --wait db
uv run alembic upgrade head
npm --prefix frontend ci
npm --prefix frontend run build
npm --prefix docs ci
npm --prefix docs run build
uv run uvicorn parcel_routing.main:app --reload
```

| Address on `127.0.0.1:8000` | Page |
| --- | --- |
| `/` | Landing page and connection requests |
| `/cabinet` | Manager cabinet (previous version at `/cabinet/legacy`) |
| `/docs/` | Integration documentation (VitePress, built from `docs/`) |
| `/api/docs` | Swagger UI |
| `/service/partners` | Review of connection requests |
| `/health` | Liveness check |

For cabinet live reload run `npm --prefix frontend run dev` and open http://127.0.0.1:5173/cabinet/. Vite proxies API requests to port 8000; set `CABINET_API_ORIGIN` to change that.

## Run the full demo

Place `parcel-routing-demo` beside this checkout (or set `PARCEL_ROUTING_DEMO_CONTEXT`). With an existing shop and catalog, set `APP_CONFIG__DB__URL`, `APP_CONFIG__ORDER_SECRET_KEY`, `DEMO_STORE__SHOP_ID` and `DEMO_STORE__SHOP_KEY` in `.env`, then:

```bash
docker compose up --build demo
```

The bookstore is on port 8001 and the carrier simulator on port 8002. Open pages through `127.0.0.1` so the widget origin matches. If the shop has no manager, setup creates `demo-manager` and prints its password once.

To start from an empty database with synthetic data, follow the [MVP walkthrough](docs/mvp-scenarios.md#local-demo-prerequisites).

## Local configuration

`.env.example` lists the settings. `APP_CONFIG__DB__URL` is required and uses the `postgresql+psycopg://` scheme; Compose serves PostGIS on `127.0.0.1:55432`. Each Git worktree needs its own `.env`.

Optional: `APP_CONFIG__CABINET_MAP_TILES` (map tile URL), `APP_CONFIG__DOCS_DIST` and `APP_CONFIG__CABINET_DIST` (build directories).

## Partner onboarding

Create a service operator; the command prompts for a password.

```bash
uv run python -m parcel_routing.modules.auth.provision_operator operator@example.com
```

The operator signs in at `/service/partners`, approves a request and sends the invitation link (valid for seven days). The shop owner sets a password, signs in at `/cabinet` and creates the API key under **Інтеграція**.

## Code layout

`src/parcel_routing/modules/` groups code by business capability. Repositories run SQL and services own transaction boundaries.

| Module | Responsibility |
| --- | --- |
| `auth` | Staff sessions, shop access, partner keys |
| `partner_applications` | Connection requests and shop activation |
| `catalog` | Carriers, pickup points, spatial search |
| `orders` | Drafts, purchases, packing, batches, plans, test waybills, handover |
| `planning` | Route choice and training tariffs |

`delengine` is the offline [catalog importer](docs/delengine-import.md). Further notes: [test waybills](docs/carrier-simulator.md), [reassignment cost comparison](docs/plan-cost-comparison.md).

## Migrations and checks

Draft a revision against a database at the current head, then review it:

```bash
uv run alembic revision --autogenerate -m "describe the change"
```

```bash
uv run alembic check
uv run ruff check .
uv run ruff format --check .
uv run pytest
npm --prefix frontend run typecheck
```

Integration tests run only when `TEST_DATABASE_URL` points to a migrated disposable database.
