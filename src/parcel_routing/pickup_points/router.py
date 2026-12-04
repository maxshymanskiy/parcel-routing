from typing import Annotated

from fastapi import APIRouter, Query

from parcel_routing.dependencies import SessionDep

from .catalog import list_pickup_points
from .schemas import PickupPointPage, PickupPointQuery

router = APIRouter(prefix="/api/v1/pickup-points", tags=["pickup points"])


@router.get("")
async def get_pickup_points(
    filters: Annotated[PickupPointQuery, Query()], session: SessionDep
) -> PickupPointPage:
    return await list_pickup_points(session, filters)
