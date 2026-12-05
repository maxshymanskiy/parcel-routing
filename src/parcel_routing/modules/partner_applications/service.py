from sqlalchemy.ext.asyncio import AsyncSession

from .repository import create_application
from .schemas import PartnerApplicationInput, PartnerApplicationReceipt


class PartnerApplicationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def submit(self, data: PartnerApplicationInput) -> PartnerApplicationReceipt:
        async with self.session.begin():
            application = await create_application(self.session, data)
            return PartnerApplicationReceipt(
                id=application.id, status=application.status
            )
