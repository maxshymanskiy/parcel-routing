from typing import Annotated

from fastapi import Depends, Query

from parcel_routing.dependencies import SessionDep

from .schemas import PickupPointQuery
from .service import CatalogService


def get_catalog(session: SessionDep) -> CatalogService:
    return CatalogService(session)


CatalogDep = Annotated[CatalogService, Depends(get_catalog)]
PickupPointFilters = Annotated[PickupPointQuery, Query()]
