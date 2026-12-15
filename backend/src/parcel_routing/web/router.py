"""Browser pages: landing, documentation, widget, cabinet and partner forms.

None of these routes are part of the OpenAPI schema. The widget page may be framed
only by the shop's own origin; the preview page only by this site.
"""

from typing import Annotated

from fastapi import APIRouter, FastAPI, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from parcel_routing.core.config import settings
from parcel_routing.modules.catalog import CITY_KATOTTG_PATTERN

from .cabinet import serve_cabinet
from .dependencies import WidgetConfigDep
from .documentation import serve_documentation
from .pages import ASSETS, render_page

router = APIRouter(include_in_schema=False)


@router.get("/", response_class=HTMLResponse)
async def landing() -> HTMLResponse:
    origin = settings.demo_store_origin
    demo_url = (
        f"{str(origin).rstrip('/')}/demo" if origin else "/docs/browser-demo.html"
    )
    return render_page("landing.html", demo_url=demo_url)


@router.get("/docs")
async def redirect_documentation(request: Request) -> RedirectResponse:
    return RedirectResponse(request.url_for("documentation", path=""))


@router.api_route("/docs/{path:path}", methods=["GET", "HEAD"])
async def documentation(path: str, request: Request) -> Response:
    return await serve_documentation(path, request)


@router.get("/widget", response_class=HTMLResponse)
async def widget(config: WidgetConfigDep) -> HTMLResponse:
    return render_page(
        "widget.html",
        frame_ancestors=config.shop_origin,
        shop_id=str(config.shop_id),
        city_katottg=config.city_katottg,
        shop_origin=config.shop_origin,
        mode="shop",
    )


@router.get("/widget/preview", response_class=HTMLResponse)
async def widget_preview(
    city_katottg: Annotated[str, Query(pattern=CITY_KATOTTG_PATTERN)],
) -> HTMLResponse:
    """Serve a read-only widget that only this site may embed."""
    return render_page(
        "widget.html",
        frame_ancestors="'self'",
        shop_id="",
        city_katottg=city_katottg,
        shop_origin="",
        mode="preview",
    )


@router.api_route("/cabinet", methods=["GET", "HEAD"])
@router.api_route("/cabinet/{path:path}", methods=["GET", "HEAD"])
async def cabinet(request: Request, path: str = "") -> Response:
    return await serve_cabinet(path, request)


@router.get("/service/partners", response_class=HTMLResponse)
async def service_partners() -> HTMLResponse:
    return render_page("service-partners.html")


@router.get("/invite", response_class=HTMLResponse)
async def partner_invite() -> HTMLResponse:
    return render_page("partner-invite.html")


async def health() -> dict[str, str]:
    return {"status": "ok"}


def register_web(app: FastAPI) -> None:
    """Mount the browser pages, static assets and the health check on ``app``."""
    app.include_router(router)
    app.mount("/assets", StaticFiles(directory=ASSETS), name="assets")
    app.add_api_route("/health", health, methods=["GET"])
