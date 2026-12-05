#!/usr/bin/env -S uv run --locked python
"""Run the bookstore demo against the PostgreSQL database configured in .env."""

import argparse
import asyncio
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from secrets import token_urlsafe
from uuid import UUID

from pydantic import PostgresDsn
from pydantic_settings import BaseSettings, DotEnvSettingsSource
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from parcel_routing.core.security import hash_shop_key
from parcel_routing.demo_seed import LOCAL_HOSTS, SeedConflict, ensure_demo_manager
from parcel_routing.models import Shop, ShopMember, StaffAccount
from parcel_routing.modules.orders.protection import OrderDataProtection

HOST = "127.0.0.1"
SERVICES = {
    "api": (8000, "parcel_routing.main:app"),
    "store": (8001, "parcel_routing.demo_store.main:app"),
    "simulator": (8002, "parcel_routing.carrier_simulator.main:create_app"),
}


def origin(service: str) -> str:
    return f"http://{HOST}:{SERVICES[service][0]}"


def in_demo_container() -> bool:
    return os.environ.get("PARCEL_ROUTING_DEMO_CONTAINER") == "1"


def configure_environment() -> UUID:
    dotenv = DotEnvSettingsSource(
        BaseSettings, env_file=".env", env_file_encoding="utf-8", case_sensitive=True
    )
    for name, value in dotenv.env_vars.items():
        if value is not None:
            os.environ.setdefault(name, value)

    try:
        shop_id = UUID(os.environ.get("DEMO_STORE__SHOP_ID", ""))
    except ValueError:
        raise ValueError(
            "Set DEMO_STORE__SHOP_ID in .env to the bookstore UUID."
        ) from None

    widget_origins = json.loads(os.environ.get("APP_CONFIG__WIDGET_ORIGINS", "{}"))
    carrier_keys = json.loads(os.environ.get("CARRIER_SIMULATOR__SHOP_KEYS", "{}"))
    if not isinstance(widget_origins, dict) or not isinstance(carrier_keys, dict):
        raise ValueError("Widget origins and simulator shop keys must be JSON objects.")
    widget_origins[str(shop_id)] = origin("store")
    carrier_keys.setdefault(str(shop_id), f"local-simulator-{shop_id}")
    carrier_bearer = os.environ.setdefault(
        "CARRIER_SIMULATOR__UKRPOSHTA_BEARER", "local-simulator-ukrposhta"
    )
    os.environ.setdefault("CARRIER_SIMULATOR__DATABASE_PATH", ".demo-carriers.sqlite3")
    os.environ.setdefault("DEMO_STORE__DELIVERY_PAYER", "STORE")
    os.environ.update(
        APP_CONFIG__CABINET_COOKIE_SECURE="false",
        APP_CONFIG__DEMO_STORE_ORIGIN=origin("store"),
        APP_CONFIG__WIDGET_ORIGINS=json.dumps(widget_origins),
        DEMO_STORE__PARCEL_ROUTING_ORIGIN=origin("api"),
        CARRIER_SIMULATOR__SHOP_KEYS=json.dumps(carrier_keys),
        SHIPMENT_SANDBOX__URL=origin("simulator"),
        SHIPMENT_SANDBOX__SHOP_KEYS=json.dumps(carrier_keys),
        SHIPMENT_SANDBOX__UKRPOSHTA_BEARER=carrier_bearer,
    )
    return shop_id


async def prepare_manager(shop_id: UUID, shop_key: str) -> tuple[str, str | None]:
    from parcel_routing.db_helper import db_helper

    try:
        async with db_helper.factory_session.begin() as session:
            shop = await session.get(Shop, shop_id, with_for_update=True)
            if shop is None or not shop.access_enabled:
                raise SeedConflict(
                    "The shop configured in .env is missing or disabled."
                )
            if shop.integration_key_hash != hash_shop_key(shop_key):
                raise SeedConflict(
                    "DEMO_STORE__SHOP_KEY does not match the configured shop."
                )

            login = await session.scalar(
                select(StaffAccount.login)
                .join(ShopMember)
                .where(ShopMember.shop_id == shop_id, ShopMember.active)
            )
            if login is not None:
                return login, None

            login = os.environ.get("PARCEL_ROUTING_DEMO_MANAGER_LOGIN", "demo-manager")
            if not login.strip():
                raise SeedConflict("The demo manager login must be nonempty.")
            configured_password = os.environ.get("PARCEL_ROUTING_DEMO_MANAGER_PASSWORD")
            password = configured_password or token_urlsafe(18)
            await ensure_demo_manager(session, shop_id, login, password)
            return login, None if configured_password else password
    finally:
        await db_helper.engine.dispose()


def prepare_api(shop_id: UUID, shop_key: str) -> None:
    try:
        db_url = PostgresDsn(os.environ.get("APP_CONFIG__DB__URL", ""))
    except ValueError:
        raise ValueError("Set APP_CONFIG__DB__URL to a valid PostgreSQL URL.") from None

    if any(host["host"] not in LOCAL_HOSTS for host in db_url.hosts()):
        raise SeedConflict("The demo launcher requires a local PostgreSQL endpoint.")
    if in_demo_container():
        if len(db_url.hosts()) != 1:
            raise SeedConflict("The Docker demo requires one local PostgreSQL address.")
        docker_url = make_url(str(db_url)).set(host="host.docker.internal")
        os.environ["APP_CONFIG__DB__URL"] = docker_url.render_as_string(
            hide_password=False
        )
    secret = os.environ.get("APP_CONFIG__ORDER_SECRET_KEY", "")
    OrderDataProtection(secret)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    login, generated_password = asyncio.run(prepare_manager(shop_id, shop_key))
    print(f"Manager cabinet: {origin('api')}/cabinet (login: {login})", flush=True)
    if generated_password:
        print(f"New manager password (save it now): {generated_password}", flush=True)


def uvicorn_command(service: str) -> list[str]:
    port, entry_point = SERVICES[service]
    bind_host = "0.0.0.0" if in_demo_container() else HOST
    command = [
        sys.executable,
        "-m",
        "uvicorn",
        entry_point,
        "--host",
        bind_host,
        "--port",
        str(port),
    ]
    if service == "simulator":
        command.extend(["--factory", "--no-access-log"])
    return command


def run_all() -> int:
    processes = {}
    try:
        for service in SERVICES:
            processes[service] = subprocess.Popen(uvicorn_command(service))

        while True:
            for service, process in processes.items():
                status = process.poll()
                if status is not None:
                    print(f"{service} exited with status {status}.", file=sys.stderr)
                    return 1
            time.sleep(0.25)
    finally:
        for process in processes.values():
            if process.poll() is None:
                process.terminate()
        for process in processes.values():
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def stop(_signum: int, _frame: object) -> None:
    raise KeyboardInterrupt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service", nargs="?", choices=("all", *SERVICES), default="all")
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parent)
    signal.signal(signal.SIGTERM, stop)

    try:
        shop_id = configure_environment()
        if args.service in {"all", "api", "store"}:
            shop_key = os.environ.get("DEMO_STORE__SHOP_KEY")
            if not shop_key:
                raise ValueError(
                    "Set DEMO_STORE__SHOP_KEY in .env to the existing shop key."
                )
            if args.service in {"all", "api"}:
                prepare_api(shop_id, shop_key)

        if args.service == "all":
            print(f"Bookstore: {origin('store')}/", flush=True)
            print(f"Carrier simulator: {origin('simulator')}/docs", flush=True)
            return run_all()
        command = uvicorn_command(args.service)
        os.execv(command[0], command)
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, SeedConflict, subprocess.CalledProcessError) as error:
        print(f"Demo startup stopped: {error}", file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print(
            "Could not prepare the manager in the configured database.", file=sys.stderr
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
