from typing import Annotated

from fastapi import Depends

from parcel_routing.dependencies import SessionDep

from .service import PartnerApplicationService


def get_partner_applications(session: SessionDep) -> PartnerApplicationService:
    return PartnerApplicationService(session)


PartnerApplicationsDep = Annotated[
    PartnerApplicationService, Depends(get_partner_applications)
]
