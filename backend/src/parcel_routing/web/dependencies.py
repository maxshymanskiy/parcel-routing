"""Resolving which shop a widget page belongs to."""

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
    """The widget configuration of an enabled shop, or 404 ``WIDGET_UNAVAILABLE``.

    The shop's own widget origin wins over the legacy per-shop setting. A shop with
    neither has no origin allowed to frame the widget, so it is treated as unknown.
    """
    auth = AuthService(session)
    shop = await auth.enabled_shop(shop_id)
    origin = (
        auth.widget_origin(shop, settings.widget_origins) if shop is not None else None
    )
    if origin is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "WIDGET_UNAVAILABLE")
    return WidgetConfig(shop_id, city_katottg, origin.rstrip("/"))


WidgetConfigDep = Annotated[WidgetConfig, Depends(get_widget_config)]
