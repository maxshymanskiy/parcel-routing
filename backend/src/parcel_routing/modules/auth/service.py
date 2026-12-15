"""Shop access rules for the cabinet and the partner API.

A shop works only while it is enabled. Callers that change a shop's orders or
batches first take the shop lock, so those changes are serialised per shop.
"""

from secrets import token_urlsafe
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.core.security import hash_shop_key
from parcel_routing.shared.origin import BrowserOrigin

from .exceptions import (
    CabinetAccessUnavailable,
    ShopKeyManagementUnavailable,
    ShopKeyStateChanged,
    UnknownShopKey,
)
from .models import Shop
from .repository import AuthRepository


class AuthService:
    """Business operations on shop access and shop keys."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._repository = AuthRepository(session)

    async def require_active_shop(self, account_id: UUID) -> UUID:
        """The shop the account works in; it must be active and enabled."""
        shop_id = await self._repository.active_shop_id(account_id)
        if shop_id is None:
            raise CabinetAccessUnavailable
        return shop_id

    async def locked_shop_by_key(self, key_hash: str) -> UUID:
        """Lock and return the enabled shop with this key hash, or fail with 401."""
        shop_id = await self._repository.enabled_shop_by_locked_key(key_hash)
        if shop_id is None:
            raise UnknownShopKey
        return shop_id

    async def lock_shop_for_changes(self, shop_id: UUID) -> None:
        """Hold the common shop lock before taking order or batch locks."""
        await self._repository.lock_shop(shop_id)

    async def is_enabled(self, shop_id: UUID, *, lock: bool = False) -> bool:
        """Whether the shop is enabled; ``lock`` also holds a shared row lock."""
        return await self._repository.is_enabled(shop_id, lock=lock)

    async def enabled_shop(self, shop_id: UUID) -> Shop | None:
        return await self._repository.enabled_shop(shop_id)

    @staticmethod
    def widget_origin(
        shop: Shop, legacy_origins: dict[UUID, BrowserOrigin]
    ) -> str | None:
        """The origin allowed to embed the widget: the shop's own, else the legacy one."""
        configured = legacy_origins.get(shop.id)
        return shop.widget_origin or (str(configured) if configured else None)

    async def can_manage_shop_key(self, account_id: UUID, shop_id: UUID) -> bool:
        return await self._repository.can_manage_shop_key(account_id, shop_id)

    async def issue_shop_key(self, account_id: UUID, *, replace: bool) -> str:
        """Create or replace the shop key and return it once; only its hash is kept.

        ``replace`` says whether the caller expects a key to exist already. If the
        shop's state differs, nothing changes, so a stale page cannot rotate a key.
        """
        shop_id = await self.require_active_shop(account_id)
        await self.lock_shop_for_changes(shop_id)
        shop = await self.enabled_shop(shop_id)
        if shop is None or not await self.can_manage_shop_key(account_id, shop_id):
            raise ShopKeyManagementUnavailable
        if (shop.integration_key_hash is not None) != replace:
            raise ShopKeyStateChanged

        key = token_urlsafe(32)
        shop.integration_key_hash = hash_shop_key(key)
        await self._session.commit()
        return key
