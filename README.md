# Parcel Routing

Parcel Routing helps small online shops plan deliveries across multiple carriers. The service includes a FastAPI API, an async SQLAlchemy engine with psycopg, and a local PostgreSQL/PostGIS stack. The API lives in `src/parcel_routing/` and its tests live in `tests/`.

Alembic manages the database schema. The initial revision enables PostGIS and creates the shop, staff account, and membership tables. The checkout widget and manager cabinet are product interfaces. The demo bookstore and carrier simulator are separate applications.

The shared carrier and pickup point catalog stores external IDs as opaque text and keys each point by its source, carrier, and external ID. Locations use `geography(Point,4326)` in longitude, latitude order. Physical limits use grams and millimeters. Display numbers, addresses, coordinates, and limits may be absent. Each point records the source snapshot time.

See [DelEngine catalog import](docs/delengine-import.md) for the offline snapshot format, import command, and verification steps.
See the [pickup-point API](docs/partner-api.md#list-pickup-points) for browsing active points by city.
See the [cabinet API](docs/cabinet-api.md) for staff sign-in and the new-order queue.
See the [browser checkout demonstration](docs/browser-demo.md) for the public widget, bookstore checkout, and cabinet flow.


Use the [MVP walkthrough](docs/mvp-scenarios.md) for a synthetic checkout,
packing, planning, test-waybill, and handover scenario on PostgreSQL/PostGIS.

## Application structure

Core owns API settings, ORM metadata, shared security and HTTP
error mapping. The database helper owns the engine and session factory. Business modules own their models, service and dependency
wiring. Repositories run SQL, and services define transaction boundaries.

- **auth** handles staff sessions, shop access and partner key lookup.
- **partner_applications** stores onboarding requests and activates approved shops.
- **catalog** owns pickup points, spatial search, and writes of normalized points.
- **delengine** is the offline adapter that validates snapshots and maps provider companies into the catalog.
- **orders** handles drafts, purchases, packing, batches, decisions, planning
  history, training waybills and handover. It uses the public auth and
  catalog services.
- **planning** chooses routes from catalog data and the versioned training
  tariff grid.
- **shared** defines the delivery payer and the web origin type. The test-waybill wire contract is owned by the shipment adapter.

The bookstore and carrier simulator live in the independent `parcel-routing-demo` checkout.

## Run in WSL

Install Python 3.14, `uv`, and Docker with the Compose plugin. On a fresh checkout, copy the sample settings and start PostGIS from the repository root:

```bash
cp .env.example .env
uv sync --locked
docker compose up -d --wait db
uv run alembic upgrade head
uv run uvicorn parcel_routing.main:app --reload
```

`uv sync --locked` creates the local `.venv` environment if needed. From another terminal, check the API response:

```bash
curl --fail http://127.0.0.1:8000/health
```

`GET /health` returns HTTP 200 and `{"status":"ok"}` without connecting to the database.

## Launch the bookstore demo with an existing database

Place the `parcel-routing-demo` repository beside this checkout or set
`PARCEL_ROUTING_DEMO_CONTEXT` to its location. Keep your existing
`APP_CONFIG__DB__URL`, `APP_CONFIG__ORDER_SECRET_KEY`, `DEMO_STORE__SHOP_ID`,
and `DEMO_STORE__SHOP_KEY` in the product `.env`. The database must already
contain the enabled shop and its pickup point catalog. Start the same Compose
command from the product checkout.

```bash
docker compose up --build demo
```

Compose runs a one-shot setup container followed by the API, the bookstore,
and the simulator. On Docker Desktop with WSL, setup and API reach the existing
PostgreSQL through `host.docker.internal`. The bookstore and API use internal
Compose DNS for server-to-server calls. Only the published loopback addresses
appear in the browser.

Open the [bookstore](http://127.0.0.1:8001/), the
[manager cabinet](http://127.0.0.1:8000/cabinet), the
[carrier simulator](http://127.0.0.1:8002/docs), or the
[partner documentation](http://127.0.0.1:8000/docs/). Use `127.0.0.1` to match
the widget origin. Compose keeps the `demo_carriers` volume and its SQLite path
so existing training waybills remain available. Stop an old all-in-one demo
container before switching if it is still using ports 8000–8002.

Setup applies migrations. If the shop has no active manager, setup creates
`demo-manager` and logs the generated password once. Set
`PARCEL_ROUTING_DEMO_MANAGER_LOGIN` and `PARCEL_ROUTING_DEMO_MANAGER_PASSWORD`
before the first launch to choose credentials. To start from a disposable empty
database, follow the [synthetic demo setup](docs/mvp-scenarios.md#local-demo-prerequisites). The local
seed tool is `uv run python tools/demo_seed.py --synthetic`.

The product image builds the VitePress docs and runs the API without the demo
repository. Local VitePress commands are `npm --prefix docs ci` and
`npm --prefix docs run build`.

## Manager cabinet

The cabinet at `/cabinet` is a React application in `frontend/` (Vite,
TypeScript, TanStack Query, dnd-kit and Leaflet). The product image builds it;
locally, build it once with Node.js 22 so the API can serve `frontend/dist`:

```bash
npm --prefix frontend ci
npm --prefix frontend run build
```

For live reload, run the API on port 8000 and start `npm --prefix frontend run dev`,
then open http://127.0.0.1:5173/cabinet/. Vite proxies `/api`, `/assets` and
`/docs` to the API; set `CABINET_API_ORIGIN` to use another API address. Set
`APP_CONFIG__CABINET_DIST` if the build is deployed elsewhere. The previous
cabinet stays at `/cabinet/legacy` until the rework is accepted.

The cabinet map uses Leaflet. Configure an OpenStreetMap-derived tile
endpoint with `APP_CONFIG__CABINET_MAP_TILES` if needed. The default uses public
OpenStreetMap tiles on demand when a manager opens the map. Quote details and
the point list remain usable when map tiles are unavailable.

## Partner website

Open the landing page at [localhost:8000](http://127.0.0.1:8000/). It
shows the quick start and accepts connection requests for review (F30).
A valid form sends a shop name, website URL, contact email, and optional
comment to POST /api/v1/partner-applications. The API stores the request as
pending and returns HTTP 201 with its reference. Validation errors return
HTTP 422.

For the live demo link, set APP_CONFIG__DEMO_STORE_ORIGIN to the storefront
origin and run the bookstore following the [local demo setup](docs/mvp-scenarios.md#local-demo-prerequisites).
The landing page links to the bookstore's widget demo at that origin's /demo.

Build the VitePress partner documentation from the repository root with
Node.js 22 and npm.

~~~bash
npm --prefix docs ci
npm --prefix docs run build
~~~

On a system that provides npm through Corepack, use corepack npm@10.9.4 in
place of npm.

The Markdown in docs is the source of the VitePress pages. The app serves the
built output publicly at /docs/. Partner requests use the shop's Bearer key,
and cabinet operations use the signed-in staff session. Set APP_CONFIG__DOCS_DIST
to the build directory if it is deployed separately. FastAPI's Swagger UI is
available at /api/docs.

## Partner onboarding (F31)

After migrating, provision a dedicated service operator in an authorized
server shell. The command prompts for a password.

```bash
uv run python -m parcel_routing.modules.auth.provision_operator operator@example.com
```

Sign in at `/service/partners`. Review a connection request, confirm the
checkout origin, and create an invitation. Use **Відкрити чернетку листа**
to send the invitation from your email client, or copy the link. The link
expires after seven days. Creating a new invitation cancels the previous
one. The link contains a secret, so share it only with the intended owner.

The owner opens the invitation, chooses a password, and signs in at
`/cabinet` using the application email. Open **Інтеграція** to get the widget
configuration and create the shop's private API key. The key is shown once.
Replacing it immediately revokes the previous key. Keep the key in the shop
server's configuration.

## Local configuration

Compose provides PostGIS at `127.0.0.1:55432` by default. Running Uvicorn in WSL gives the API and tests the same Python environment and enables local reload.

The app requires `APP_CONFIG__DB__URL` in `.env` or the process environment. Use a `postgresql+psycopg://` URL for the bundled async driver. Settings validate the URL with Pydantic's `PostgresDsn`. Set `APP_CONFIG__DB__ECHO=true` to log SQL during development. Compose reads the `POSTGRES_*` variables from the same `.env`. If you change the database name, credentials, or host port, update the connection URL to match.

Keep `.env` in the repository root. When Uvicorn starts from `src/`, settings fall back to the parent directory if the working directory has no `.env`.

Each Git worktree needs its own `.env`. From the review worktree root, run `cp .env.example .env` if the file is missing. If your local development database is already running, use its connection URL in the review worktree for `alembic check`. For a separate Compose database, set a free `POSTGRES_PORT` and use the same port in `APP_CONFIG__DB__URL`.

Stop the containers with `docker compose down`.

Database-backed FastAPI routes import `SessionDep` from `parcel_routing.dependencies` and declare `session: SessionDep`. `DatabaseHelper` creates the engine and its session factory together. The dependency opens and closes one session per request, and write operations set their own transaction boundaries. The API, DelEngine importer, and Alembic validate the same database settings. Alembic uses its own migration engine. The importer and Alembic can run without the API's web configuration.

## Database migrations

Run Alembic from the repository root. It uses `APP_CONFIG__DB__URL`, the same setting as the application. For a new database, the migration role needs permission to create the PostGIS extension, or an administrator must enable it before running migrations.

```bash
uv run alembic heads
uv run alembic upgrade head
uv run alembic current
uv run alembic check
```

Run `upgrade head` on a fresh database and again on a test database at the previous revision when reviewing a new migration. Check that `heads` reports one revision and `check` reports no pending schema changes. On a disposable database, `uv run alembic downgrade base` removes the application tables and their data. The PostGIS extension stays installed.

To draft a new revision, run `uv run --locked alembic revision --autogenerate -m "describe the change"` against a development database at the current head. Alembic runs Ruff lint with fixes and Ruff formatting on the generated file. Review the output before applying it. Alembic autogenerate handles application tables and indexes. The initial revision explicitly enables PostGIS because extension installation must be specified separately.

## Run checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
npm --prefix frontend run typecheck
```

For integration tests, apply migrations on a local test database and pass its connection URL:

```bash
TEST_DATABASE_URL=postgresql+psycopg://parcel_routing:parcel_routing_dev@127.0.0.1:55432/parcel_routing uv run pytest
```

With `TEST_DATABASE_URL` set, the integration tests query PostGIS through a request-scoped session and verify shop and membership constraints. The schema tests roll back their inserts. With the variable unset, pytest skips the integration tests and runs the remaining tests independently.
