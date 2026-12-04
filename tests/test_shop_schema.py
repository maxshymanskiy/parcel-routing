import os
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from parcel_routing.models import Base, Shop, ShopMember, StaffAccount

pytestmark = pytest.mark.anyio


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("set TEST_DATABASE_URL to run the live schema checks")

    engine = create_async_engine(database_url)
    try:
        async with AsyncSession(engine) as session:
            yield session
    finally:
        await engine.dispose()


@pytest.fixture
async def shop_and_account(session: AsyncSession) -> tuple[Shop, StaffAccount]:
    shop = Shop(name="Test bookshop", integration_key_hash=f"test-key-hash-{uuid4()}")
    account = StaffAccount(
        login=f"test-login-{uuid4()}", password_hash="test-password-hash"
    )
    session.add_all([shop, account])
    await session.flush()
    return shop, account


async def assert_rejected(session: AsyncSession, record: Base, constraint: str) -> None:
    with pytest.raises(IntegrityError) as error:
        async with session.begin_nested():
            session.add(record)
            await session.flush()

    assert error.value.orig.diag.constraint_name == constraint


async def test_shop_can_have_one_active_member_and_keep_inactive_members_f32(
    session: AsyncSession, shop_and_account: tuple[Shop, StaffAccount]
) -> None:
    shop, owner = shop_and_account
    other_shop = Shop(
        name="Other bookshop", integration_key_hash=f"test-key-hash-{uuid4()}"
    )
    manager = StaffAccount(
        login=f"test-login-{uuid4()}", password_hash="test-password-hash"
    )
    session.add_all([other_shop, manager])
    await session.flush()

    owner_membership = ShopMember(
        shop_id=shop.id, account_id=owner.id, role="owner", active=True
    )
    manager_membership = ShopMember(
        shop_id=shop.id, account_id=manager.id, role="manager"
    )
    other_membership = ShopMember(
        shop_id=other_shop.id, account_id=manager.id, role="manager", active=True
    )
    session.add_all([owner_membership, manager_membership, other_membership])
    await session.flush()

    assert shop.access_enabled is False
    assert manager_membership.active is False

    with pytest.raises(IntegrityError) as error:
        async with session.begin_nested():
            manager_membership.active = True
            await session.flush()

    assert error.value.orig.diag.constraint_name == "uq_shop_member_active_shop"

    owner_membership.active = False
    await session.flush()
    manager_membership.active = True
    await session.flush()


async def test_shop_key_hash_and_staff_login_are_unique(
    session: AsyncSession, shop_and_account: tuple[Shop, StaffAccount]
) -> None:
    shop, account = shop_and_account
    await assert_rejected(
        session,
        Shop(name="Duplicate hash", integration_key_hash=shop.integration_key_hash),
        "uq_shop_integration_key_hash",
    )
    await assert_rejected(
        session,
        StaffAccount(login=account.login, password_hash="another-test-password-hash"),
        "uq_staff_account_login",
    )


async def test_shop_name_is_limited_to_255_characters(session: AsyncSession) -> None:
    shop = Shop(name="x" * 255, integration_key_hash=f"test-key-hash-{uuid4()}")
    session.add(shop)
    await session.flush()

    with pytest.raises(DataError) as error:
        async with session.begin_nested():
            shop.name = "x" * 256
            await session.flush()

    assert error.value.orig.sqlstate == "22001"


async def test_membership_requires_valid_shop_account_and_role(
    session: AsyncSession, shop_and_account: tuple[Shop, StaffAccount]
) -> None:
    shop, account = shop_and_account
    await assert_rejected(
        session,
        ShopMember(shop_id=uuid4(), account_id=account.id, role="manager"),
        "shop_member_shop_id_fkey",
    )
    await assert_rejected(
        session,
        ShopMember(shop_id=shop.id, account_id=uuid4(), role="manager"),
        "shop_member_account_id_fkey",
    )
    await assert_rejected(
        session,
        ShopMember(shop_id=shop.id, account_id=account.id, role="viewer"),
        "ck_shop_member_role",
    )


async def test_membership_pair_is_unique_even_when_inactive(
    session: AsyncSession, shop_and_account: tuple[Shop, StaffAccount]
) -> None:
    shop, account = shop_and_account
    session.add(ShopMember(shop_id=shop.id, account_id=account.id, role="owner"))
    await session.flush()
    await assert_rejected(
        session,
        ShopMember(shop_id=shop.id, account_id=account.id, role="manager"),
        "shop_member_pkey",
    )
