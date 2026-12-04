from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Query, status
from sqlalchemy import select

from parcel_routing.config import settings
from parcel_routing.dependencies import SessionDep
from parcel_routing.models import Shop
from parcel_routing.pickup_points import CITY_KATOTTG_PATTERN


@dataclass(frozen=True, slots=True)
class WidgetConfig:
    shop_id: UUID
    city_katottg: str
    shop_origin: str


async def get_widget_config(
    shop_id: UUID,
    city_katottg: Annotated[str, Query(pattern=CITY_KATOTTG_PATTERN)],
    session: SessionDep,
) -> WidgetConfig:
    origin = settings.widget_origins.get(shop_id)
    if origin is None or not await session.scalar(
        select(Shop.id).where(Shop.id == shop_id, Shop.access_enabled)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "WIDGET_UNAVAILABLE")
    return WidgetConfig(shop_id, city_katottg, str(origin).rstrip("/"))


WidgetConfigDep = Annotated[WidgetConfig, Depends(get_widget_config)]
