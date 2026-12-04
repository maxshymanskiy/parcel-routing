from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from .dependencies import WidgetConfigDep
from .pages import render_page

router = APIRouter(include_in_schema=False)


@router.get("/widget", response_class=HTMLResponse)
async def widget(config: WidgetConfigDep) -> HTMLResponse:
    return render_page(
        "widget.html",
        frame_ancestors=config.shop_origin,
        shop_id=str(config.shop_id),
        city_katottg=config.city_katottg,
        shop_origin=config.shop_origin,
    )


@router.get("/cabinet", response_class=HTMLResponse)
async def cabinet() -> HTMLResponse:
    return render_page("cabinet.html")
