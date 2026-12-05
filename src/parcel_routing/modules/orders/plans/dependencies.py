from typing import Annotated

from fastapi import Depends

from parcel_routing.dependencies import SessionDep

from .service import BatchPlanService


def get_plan_service(session: SessionDep) -> BatchPlanService:
    return BatchPlanService(session)


BatchPlanServiceDep = Annotated[BatchPlanService, Depends(get_plan_service)]
