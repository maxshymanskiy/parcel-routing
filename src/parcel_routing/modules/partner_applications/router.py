from fastapi import APIRouter, status

from .dependencies import PartnerApplicationsDep
from .schemas import PartnerApplicationInput, PartnerApplicationReceipt

router = APIRouter(prefix="/api/v1/partner-applications", tags=["partner applications"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def submit_partner_application(
    data: PartnerApplicationInput, applications: PartnerApplicationsDep
) -> PartnerApplicationReceipt:
    return await applications.submit(data)
