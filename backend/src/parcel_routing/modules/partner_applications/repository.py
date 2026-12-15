"""Queries on partner applications; the lock queries hold a row lock."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import PartnerApplication
from .schemas import PartnerApplicationInput


async def create_application(
    session: AsyncSession, data: PartnerApplicationInput
) -> PartnerApplication:
    application = PartnerApplication(
        shop_name=data.shop_name,
        website_url=str(data.website_url),
        email=data.email,
        comment=data.comment or None,
    )
    session.add(application)
    await session.flush()
    return application


async def list_applications(
    session: AsyncSession, *, limit: int, offset: int
) -> list[PartnerApplication]:
    return list(
        await session.scalars(
            select(PartnerApplication)
            .order_by(PartnerApplication.created_at.desc(), PartnerApplication.id)
            .limit(limit)
            .offset(offset)
        )
    )


async def lock_application(
    session: AsyncSession, application_id: UUID
) -> PartnerApplication | None:
    return await session.scalar(
        select(PartnerApplication)
        .where(PartnerApplication.id == application_id)
        .with_for_update()
    )


async def lock_application_by_invite(
    session: AsyncSession, token_hash: str
) -> PartnerApplication | None:
    return await session.scalar(
        select(PartnerApplication)
        .where(
            PartnerApplication.invite_token_hash == token_hash,
            PartnerApplication.status == "invited",
        )
        .with_for_update()
    )
