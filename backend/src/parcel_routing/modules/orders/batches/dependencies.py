from typing import Annotated

from fastapi import Depends

from parcel_routing.dependencies import SessionDep

from .service import BatchService


def get_batch_service(session: SessionDep) -> BatchService:
    return BatchService(session)


BatchServiceDep = Annotated[BatchService, Depends(get_batch_service)]
