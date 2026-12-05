from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from .exceptions import CabinetAccessUnavailable, UnknownShopKey
from .repository import AuthRepository


class AuthService:
    def __init__(self, session: AsyncSession) -> None:
        self._repository = AuthRepository(session)

    async def find_active_shop(self, account_id: UUID) -> UUID | None:
        return await self._repository.active_shop_id(account_id)

    async def require_active_shop(self, account_id: UUID) -> UUID:
        shop_id = await self.find_active_shop(account_id)
        if shop_id is None:
            raise CabinetAccessUnavailable
        return shop_id

    async def locked_shop_by_key(self, key_hash: str) -> UUID:
        shop_id = await self._repository.enabled_shop_by_locked_key(key_hash)
        if shop_id is None:
            raise UnknownShopKey
        return shop_id

    async def lock_shop_for_changes(self, shop_id: UUID) -> None:
        """Hold the common shop lock before taking order or batch locks."""
        await self._repository.lock_shop(shop_id)

    async def is_enabled(self, shop_id: UUID, *, lock: bool = False) -> bool:
        return await self._repository.is_enabled(shop_id, lock=lock)
