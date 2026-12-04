# Parcel Routing

Parcel Routing helps small online shops plan deliveries across multiple carriers. The current scaffold includes a FastAPI API, an async SQLAlchemy engine with psycopg, and a local PostgreSQL/PostGIS stack. The API lives in `src/parcel_routing/` and its tests live in `tests/`.

The database schema and migrations, demo shop, checkout widget, manager dashboard, and carrier simulator are planned for later pull requests.

## Run in WSL

Install Python 3.14, `uv`, and Docker with the Compose plugin. On a fresh checkout, copy the sample settings and start PostGIS from the repository root:

```bash
cp .env.example .env
uv sync --locked
docker compose up -d --wait db
uv run uvicorn parcel_routing.main:app --reload
```

`uv sync --locked` creates the local `.venv` environment if needed. From another terminal, check the API response:

```bash
curl --fail http://127.0.0.1:8000/health
```

`GET /health` returns HTTP 200 and `{"status":"ok"}` without connecting to the database.

## Local configuration

Compose provides PostGIS at `127.0.0.1:55432` by default. Running Uvicorn in WSL gives the API and tests the same Python environment and enables local reload.

The app requires `APP_CONFIG__DB__URL` in `.env` or the process environment. Set `APP_CONFIG__DB__ECHO=true` to log SQL during development. Compose reads the `POSTGRES_*` variables from the same `.env`. If you change the database name, credentials, or host port, update the connection URL to match.

Keep `.env` in the repository root. When Uvicorn starts from `src/`, settings fall back to the parent directory if the working directory has no `.env`.

Stop the containers with `docker compose down`.

## Run checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

For the integration test, start PostGIS with `docker compose up -d --wait db` and pass the local connection URL:

```bash
TEST_DATABASE_URL=postgresql+psycopg://parcel_routing:parcel_routing_dev@127.0.0.1:55432/parcel_routing uv run pytest
```

With `TEST_DATABASE_URL` set, the integration test queries PostGIS through a request-scoped session. With the variable unset, pytest skips the PostGIS test and runs the remaining tests independently.
