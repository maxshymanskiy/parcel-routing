"""The built React cabinet, served by the backend itself."""

from html import escape

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from parcel_routing.core.config import settings

from .pages import page_headers


async def serve_cabinet(path: str, request: Request) -> Response:
    """Serve the built React cabinet; unknown paths are client-side routes.

    Files under ``assets/`` are fingerprinted by the build and cached for a year.
    Every other path gets ``index.html`` with the map tile URL filled in.
    """
    directory = settings.cabinet_dist
    index = directory / "index.html"
    if not index.is_file():
        return HTMLResponse(
            '<!doctype html><html lang="uk"><title>Кабінет</title>'
            "<body><h1>Кабінет тимчасово недоступний</h1>"
            "<p>Зберіть фронтенд: <code>npm run build</code> у каталозі "
            "<code>frontend</code>.</p></body></html>",
            status_code=503,
            headers=page_headers(),
        )
    if path.startswith("assets/"):
        try:
            response = await StaticFiles(directory=directory).get_response(
                path, request.scope
            )
        except HTTPException:
            return Response(status_code=404)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response
    page = index.read_text(encoding="utf-8").replace(
        "__MAP_TILES__", escape(settings.cabinet_map_tiles, quote=True)
    )
    return HTMLResponse(page, headers=page_headers())
