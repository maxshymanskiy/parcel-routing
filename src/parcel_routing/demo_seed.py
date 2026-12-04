"""Provision a local, synthetic shop, manager, and pickup-point catalog."""

import argparse
import asyncio
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid5

from fastapi_users.password import PasswordHelper
from geoalchemy2 import WKTElement
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.models import Carrier, PickupPoint, Shop, ShopMember, StaffAccount
from parcel_routing.partner_api.protection import hash_shop_key

DEMO_SHOP_ID = UUID("2d4edf96-19ea-4ef1-88a2-9b747ca4b273")
DEMO_NAMESPACE = UUID("b4ef5ad3-cb19-40a8-bdce-231bbadd4c8d")
DEMO_SHOP_NAME = "Палітурка (synthetic demo)"
DEMO_SOURCE = "synthetic-demo"
RIVNE_KATOTTG = "UA56060470010041018"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]"}


@dataclass(frozen=True)
class DemoPoint:
    carrier_code: str
    number: str
    address: str
    longitude: float
    latitude: float
    max_weight_g: int


POINTS = (
    DemoPoint(
        "novaposhta",
        "44",
        "Нова пошта №44 · вул. Навчальна, 44",
        26.250,
        50.620,
        10_000,
    ),
    DemoPoint("meest", "82", "Meest №82 · вул. Прикладна, 82", 26.2605, 50.620, 10_000),
    DemoPoint(
        "ukrposhta",
        "33027",
        "Укрпошта №33027 · вул. Тестова, 27",
        26.250,
        50.6228,
        5_000,
    ),
)


class SeedConflict(Exception):
    """An existing configuration conflicts with the synthetic fixtures."""


async def _seed_manager(
    session: AsyncSession, shop_id: UUID, login: str, password: str
) -> None:
    password_helper = PasswordHelper()
    account = await session.scalar(
        select(StaffAccount).where(StaffAccount.login == login)
    )
    if account is None:
        active_member = await session.scalar(
            select(ShopMember).where(ShopMember.shop_id == shop_id, ShopMember.active)
        )
        if active_member is not None:
            raise SeedConflict("The shop already has an active staff member.")
        account = StaffAccount(
            login=login, password_hash=password_helper.hash(password)
        )
        session.add(account)
        await session.flush()
        session.add(
            ShopMember(
                shop_id=shop_id, account_id=account.id, role="manager", active=True
            )
        )
        return

    member = await session.get(ShopMember, (shop_id, account.id))
    if member is None or not member.active:
        raise SeedConflict("The configured login already belongs to another account.")
    password_matches, _ = password_helper.verify_and_update(
        password, account.password_hash
    )
    if not password_matches:
        raise SeedConflict("The configured password differs from the existing fixture.")


async def _seed_point(session: AsyncSession, point: DemoPoint) -> None:
    carrier = await session.scalar(
        select(Carrier).where(Carrier.adapter_code == point.carrier_code)
    )
    if carrier is None:
        carrier = Carrier(
            adapter_code=point.carrier_code,
            delengine_company_id=uuid5(DEMO_NAMESPACE, point.carrier_code),
        )
        session.add(carrier)
        await session.flush()

    pickup_point = await session.scalar(
        select(PickupPoint).where(
            PickupPoint.carrier_id == carrier.id,
            PickupPoint.source == DEMO_SOURCE,
            PickupPoint.external_id == point.number,
        )
    )
    if pickup_point is None:
        session.add(
            PickupPoint(
                carrier_id=carrier.id,
                source=DEMO_SOURCE,
                external_id=point.number,
                city_katottg=RIVNE_KATOTTG,
                point_type="branch",
                number=point.number,
                address=point.address,
                active=True,
                snapshot_at=datetime.now(UTC),
                location=WKTElement(
                    f"POINT({point.longitude} {point.latitude})", srid=4326
                ),
                max_weight_g=point.max_weight_g,
                max_length_mm=600,
                max_width_mm=450,
                max_height_mm=400,
            )
        )
    elif (
        not pickup_point.active
        or pickup_point.city_katottg != RIVNE_KATOTTG
        or pickup_point.point_type != "branch"
    ):
        raise SeedConflict("An existing synthetic point has conflicting data.")


async def seed_demo(
    session: AsyncSession,
    *,
    shop_id: UUID,
    shop_key: str,
    login: str,
    password: str,
) -> None:
    async with session.begin():
        key_hash = hash_shop_key(shop_key)
        shop = await session.get(Shop, shop_id)
        if shop is None:
            if await session.scalar(
                select(Shop.id).where(Shop.integration_key_hash == key_hash)
            ):
                raise SeedConflict("Another shop already uses the configured key.")
            session.add(
                Shop(
                    id=shop_id,
                    name=DEMO_SHOP_NAME,
                    access_enabled=True,
                    integration_key_hash=key_hash,
                )
            )
            await session.flush()
        elif (
            shop.name != DEMO_SHOP_NAME
            or shop.integration_key_hash != key_hash
            or not shop.access_enabled
        ):
            raise SeedConflict("The configured ID belongs to a different shop or key.")

        await _seed_manager(session, shop_id, login, password)
        for point in POINTS:
            await _seed_point(session, point)


async def _run_seed(shop_id: UUID, shop_key: str, login: str, password: str) -> None:
    from parcel_routing.config import settings
    from parcel_routing.db_helper import db_helper

    if any(host["host"] not in LOCAL_HOSTS for host in settings.db.url.hosts()):
        raise SeedConflict("Synthetic fixtures require a local PostgreSQL endpoint.")
    try:
        async with db_helper.factory_session() as session:
            await seed_demo(
                session,
                shop_id=shop_id,
                shop_key=shop_key,
                login=login,
                password=password,
            )
    finally:
        await db_helper.engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="Confirm that this is a local demo database.",
    )
    args = parser.parse_args()
    if not args.synthetic:
        parser.error("pass --synthetic to seed a local demo database")

    shop_key = os.environ.get("DEMO_STORE__SHOP_KEY")
    password = os.environ.get("PARCEL_ROUTING_DEMO_MANAGER_PASSWORD")
    if not shop_key or not password:
        parser.error(
            "set DEMO_STORE__SHOP_KEY and PARCEL_ROUTING_DEMO_MANAGER_PASSWORD"
        )

    login = os.environ.get("PARCEL_ROUTING_DEMO_MANAGER_LOGIN", "demo-manager")
    if not login.strip():
        parser.error("PARCEL_ROUTING_DEMO_MANAGER_LOGIN must be nonempty")

    try:
        shop_id = UUID(os.environ.get("DEMO_STORE__SHOP_ID", str(DEMO_SHOP_ID)))
    except ValueError:
        parser.error("DEMO_STORE__SHOP_ID must be a UUID")

    try:
        asyncio.run(_run_seed(shop_id, shop_key, login, password))
    except SeedConflict as error:
        parser.exit(1, f"Synthetic demo setup stopped: {error}\n")
    print(f"Synthetic demo ready. Shop ID {shop_id}. Manager login {login}.")


if __name__ == "__main__":
    main()
