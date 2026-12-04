from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Query, status

from parcel_routing.core.config import settings
from parcel_routing.dependencies import SessionDep
from parcel_routing.modules.auth.service import AuthService
from parcel_routing.modules.catalog import CITY_KATOTTG_PATTERN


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
    if origin is None or not await AuthService(session).is_enabled(shop_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "WIDGET_UNAVAILABLE")
    return WidgetConfig(shop_id, city_katottg, str(origin).rstrip("/"))


WidgetConfigDep = Annotated[WidgetConfig, Depends(get_widget_config)]
