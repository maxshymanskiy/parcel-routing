from uuid import UUID

from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.models import PickupPoint, Shop, ShopMember, ShopOrder, StaffAccount

from .schemas import NewOrderItem, NewOrderPage


async def find_active_shop(session: AsyncSession, account_id: UUID) -> UUID | None:
    return await session.scalar(
        select(ShopMember.shop_id)
        .join(Shop)
        .where(
            ShopMember.account_id == account_id,
            ShopMember.active,
            Shop.access_enabled,
        )
    )


class StaffUserDatabase(SQLAlchemyUserDatabase[StaffAccount, UUID]):
    async def get_by_email(self, email: str) -> StaffAccount | None:
        # FastAPI Users passes the OAuth2 username to this adapter's lookup.
        account = await self.session.scalar(
            select(StaffAccount).where(StaffAccount.login == email)
        )
        if account is None or await find_active_shop(self.session, account.id) is None:
            return None
        return account


async def list_new_orders(
    session: AsyncSession, shop_id: UUID, *, limit: int, offset: int
) -> NewOrderPage:
    result = await session.execute(
        select(
            ShopOrder.id.label("order_id"),
            ShopOrder.external_order_id,
            ShopOrder.initial_pickup_point_id.label("pickup_point_id"),
            PickupPoint.address.label("pickup_point_address"),
            ShopOrder.delivery_payer,
            ShopOrder.allow_alternatives,
        )
        .join(PickupPoint, ShopOrder.initial_pickup_point_id == PickupPoint.id)
        .where(ShopOrder.shop_id == shop_id, ShopOrder.state == "accepted")
        .order_by(ShopOrder.external_order_id, ShopOrder.id)
        .offset(offset)
        .limit(limit + 1)
    )
    rows = result.mappings().all()
    return NewOrderPage(
        items=[NewOrderItem.model_validate(row) for row in rows[:limit]],
        next_offset=offset + limit if len(rows) > limit else None,
    )
