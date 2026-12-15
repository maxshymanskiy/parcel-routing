"""Queries about shops, accounts and their membership."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Shop, ShopMember, StaffAccount


class AuthRepository:
    """Shop and account lookups; some take row locks for the caller's transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def staff_by_login(self, login: str) -> StaffAccount | None:
        return await self.session.scalar(
            select(StaffAccount).where(StaffAccount.login == login)
        )

    async def active_shop_id(self, account_id: UUID) -> UUID | None:
        return await self.session.scalar(
            select(ShopMember.shop_id)
            .join(Shop)
            .where(
                ShopMember.account_id == account_id,
                ShopMember.active,
                Shop.access_enabled,
            )
        )

    async def enabled_shop_by_locked_key(self, key_hash: str) -> UUID | None:
        return await self.session.scalar(
            select(Shop.id)
            .where(Shop.integration_key_hash == key_hash, Shop.access_enabled)
            .with_for_update()
        )

    async def lock_shop(self, shop_id: UUID) -> None:
        await self.session.scalar(
            select(Shop.id).where(Shop.id == shop_id).with_for_update()
        )

    async def is_enabled(self, shop_id: UUID, *, lock: bool) -> bool:
        query = select(Shop.id).where(Shop.id == shop_id, Shop.access_enabled)
        if lock:
            query = query.with_for_update(read=True)
        return await self.session.scalar(query) is not None

    async def enabled_shop(self, shop_id: UUID) -> Shop | None:
        return await self.session.scalar(
            select(Shop).where(Shop.id == shop_id, Shop.access_enabled)
        )

    async def can_manage_shop_key(self, account_id: UUID, shop_id: UUID) -> bool:
        query = select(ShopMember.account_id).where(
            ShopMember.account_id == account_id,
            ShopMember.shop_id == shop_id,
            ShopMember.active,
            ShopMember.role == "owner",
        )
        return await self.session.scalar(query) is not None
