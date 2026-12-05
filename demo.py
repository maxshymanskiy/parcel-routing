"""Prepare and run the product API for the local Docker demonstration."""

import argparse
import asyncio
import json
import os
import subprocess
import sys
from secrets import token_urlsafe
from uuid import UUID

from pydantic import PostgresDsn
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from parcel_routing.core.security import hash_shop_key
from parcel_routing.models import Shop, ShopMember, StaffAccount
from parcel_routing.modules.orders.protection import OrderDataProtection
from tools.demo_seed import (
    LOCAL_HOSTS,
    SeedConflict,
    ensure_demo_manager,
    seed_demo,
)

API_ORIGIN = "http://127.0.0.1:8000"
STORE_ORIGIN = "http://127.0.0.1:8001"


def configure_database() -> None:
    try:
        db_url = PostgresDsn(os.environ.get("APP_CONFIG__DB__URL", ""))
    except ValueError:
        raise ValueError("Set APP_CONFIG__DB__URL to a valid PostgreSQL URL.") from None

    hosts = db_url.hosts()
    if len(hosts) != 1 or hosts[0]["host"] not in LOCAL_HOSTS:
        raise SeedConflict("The Docker demo requires one local PostgreSQL address.")
    docker_url = make_url(str(db_url)).set(host="host.docker.internal")
    os.environ["APP_CONFIG__DB__URL"] = docker_url.render_as_string(hide_password=False)


def configure_api(shop_id: UUID) -> None:
    widget_origins = json.loads(os.environ.get("APP_CONFIG__WIDGET_ORIGINS") or "{}")
    carrier_keys = json.loads(os.environ.get("SHIPMENT_SANDBOX__SHOP_KEYS") or "{}")
    if not isinstance(widget_origins, dict) or not isinstance(carrier_keys, dict):
        raise ValueError("Widget origins and simulator shop keys must be JSON objects.")
    widget_origins[str(shop_id)] = STORE_ORIGIN
    carrier_keys.setdefault(str(shop_id), f"local-simulator-{shop_id}")
    os.environ.update(
        APP_CONFIG__CABINET_COOKIE_SECURE="false",
        APP_CONFIG__DEMO_STORE_ORIGIN=STORE_ORIGIN,
        APP_CONFIG__WIDGET_ORIGINS=json.dumps(widget_origins),
        SHIPMENT_SANDBOX__SHOP_KEYS=json.dumps(carrier_keys),
    )


async def prepare_manager(shop_id: UUID, shop_key: str) -> tuple[str, str | None]:
    from parcel_routing.db_helper import db_helper

    try:
        async with db_helper.factory_session.begin() as session:
            shop = await session.get(Shop, shop_id, with_for_update=True)
            if (
                shop is None
                and os.environ.get("PARCEL_ROUTING_DEMO_SEED_SYNTHETIC") == "1"
            ):
                login = (
                    os.environ.get("PARCEL_ROUTING_DEMO_MANAGER_LOGIN")
                    or "demo-manager"
                )
                configured_password = os.environ.get(
                    "PARCEL_ROUTING_DEMO_MANAGER_PASSWORD"
                )
                password = configured_password or token_urlsafe(18)
                await seed_demo(
                    session,
                    shop_id=shop_id,
                    shop_key=shop_key,
                    login=login,
                    password=password,
                )
                return login, None if configured_password else password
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


def prepare_api(shop_id: UUID) -> None:
    shop_key = os.environ.get("DEMO_STORE__SHOP_KEY")
    if not shop_key:
        raise ValueError("Set DEMO_STORE__SHOP_KEY to the local shop key.")
    OrderDataProtection(os.environ.get("APP_CONFIG__ORDER_SECRET_KEY", ""))
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    login, generated_password = asyncio.run(prepare_manager(shop_id, shop_key))
    print(f"Manager cabinet: {API_ORIGIN}/cabinet (login: {login})", flush=True)
    if generated_password:
        print(f"New manager password (save it now): {generated_password}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "api"))
    args = parser.parse_args()

    try:
        try:
            shop_id = UUID(os.environ.get("DEMO_STORE__SHOP_ID", ""))
        except ValueError:
            raise ValueError("Set DEMO_STORE__SHOP_ID to the bookstore UUID.") from None
        configure_database()
        if args.stage == "prepare":
            prepare_api(shop_id)
            return 0
        configure_api(shop_id)
        os.execv(
            sys.executable,
            [
                sys.executable,
                "-m",
                "uvicorn",
                "parcel_routing.main:app",
                "--host",
                "0.0.0.0",
                "--port",
                "8000",
            ],
        )
    except (OSError, ValueError, SeedConflict, subprocess.CalledProcessError) as error:
        print(f"Demo API startup stopped: {error}", file=sys.stderr)
    except SQLAlchemyError:
        print(
            "Could not prepare the manager in the configured database.", file=sys.stderr
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
