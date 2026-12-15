"""The public pickup-point listing."""

from fastapi import APIRouter

from .dependencies import CatalogDep, PickupPointFilters
from .schemas import PickupPointPage

router = APIRouter(prefix="/api/v1/pickup-points", tags=["pickup points"])


@router.get("")
async def get_pickup_points(
    filters: PickupPointFilters, catalog: CatalogDep
) -> PickupPointPage:
    return await catalog.list_pickup_points(filters)
