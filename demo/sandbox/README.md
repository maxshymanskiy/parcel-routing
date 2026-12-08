# Parcel Routing demonstration

This repository contains two standalone FastAPI applications. The bookstore
embeds the Parcel Routing checkout widget and calls the partner HTTP API.
The carrier sandbox implements the training waybill HTTP contract and
persists the issued numbers in SQLite. Neither app installs Parcel Routing.

Put this checkout beside the Parcel Routing product checkout and run
`docker compose up --build demo` from the product directory. The product
README and `docs/mvp-scenarios.md` describe the database and environment.
Set `PARCEL_ROUTING_DEMO_CONTEXT` in the product checkout if these repositories
are in different directories.

For independent deployment, build this Dockerfile once and use separate
containers for the two entry points.

- Bookstore · `/demo/.venv/bin/python -m uvicorn parcel_routing_demo.bookstore.main:app --host 0.0.0.0 --port 8001`
- Carrier sandbox · `/demo/.venv/bin/python -m uvicorn parcel_routing_demo.carrier_simulator.main:create_app --factory --host 0.0.0.0 --port 8002 --no-access-log`

The bookstore reads its shop ID and private key from `DEMO_STORE__SHOP_ID`
and `DEMO_STORE__SHOP_KEY`. `DEMO_STORE__PARCEL_ROUTING_ORIGIN` is the browser
origin of the product. Set `DEMO_STORE__PARCEL_ROUTING_API_ORIGIN` separately
when the bookstore reaches the API over an internal network.

For the sandbox, set `CARRIER_SIMULATOR__DATABASE_PATH`,
`CARRIER_SIMULATOR__SHOP_KEYS` (a JSON object keyed by shop UUID), and
`CARRIER_SIMULATOR__UKRPOSHTA_BEARER`. Mount the same SQLite data directory on
subsequent launches for recovery of previously issued waybills.

Run `uv run --locked pytest` to check the HTTP contracts, including repeated
requests and persistence across sandbox restarts.
