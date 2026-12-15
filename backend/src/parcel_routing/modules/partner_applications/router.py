"""Partner applications: the public form and the operator review queue."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from parcel_routing.modules.auth.dependencies import ServiceOperatorDep

from .dependencies import PartnerApplicationsDep
from .schemas import (
    ApplicationReviewPage,
    InviteAcceptance,
    InviteReceipt,
    InviteRequest,
    PartnerApplicationInput,
    PartnerApplicationReceipt,
)

router = APIRouter(prefix="/api/v1/partner-applications", tags=["partner applications"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def submit_partner_application(
    data: PartnerApplicationInput, applications: PartnerApplicationsDep
) -> PartnerApplicationReceipt:
    return await applications.submit(data)


@router.post("/accept-invite", status_code=status.HTTP_204_NO_CONTENT)
async def accept_partner_invite(
    data: InviteAcceptance, applications: PartnerApplicationsDep
) -> None:
    await applications.accept_invite(data)


review_router = APIRouter(
    prefix="/api/v1/cabinet/service/partner-applications", tags=["service operators"]
)


@review_router.get("")
async def list_partner_applications(
    _operator: ServiceOperatorDep,
    applications: PartnerApplicationsDep,
    response: Response,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ApplicationReviewPage:
    response.headers["Cache-Control"] = "no-store"
    return await applications.review_queue(limit=limit, offset=offset)


@review_router.post("/{application_id}/invite")
async def issue_partner_invite(
    application_id: UUID,
    data: InviteRequest,
    response: Response,
    _operator: ServiceOperatorDep,
    applications: PartnerApplicationsDep,
) -> InviteReceipt:
    invite = await applications.issue_invite(application_id, data)
    response.headers["Cache-Control"] = "no-store"
    return invite
