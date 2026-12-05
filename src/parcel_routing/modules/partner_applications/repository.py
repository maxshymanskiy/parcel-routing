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
