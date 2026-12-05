from fastapi import APIRouter, FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from .dependencies import WidgetConfigDep
from .pages import ASSETS, render_page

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


def register_web(app: FastAPI) -> None:
    app.include_router(router)
    app.mount("/assets", StaticFiles(directory=ASSETS), name="assets")
    app.add_api_route("/health", health, methods=["GET"])


async def health() -> dict[str, str]:
    return {"status": "ok"}
