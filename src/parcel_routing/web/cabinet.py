from html import escape

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from parcel_routing.core.config import settings

PAGE_HEADERS = {
    "Content-Security-Policy": "frame-ancestors 'none'",
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
}


async def serve_cabinet(path: str, request: Request) -> Response:
    """Serve the built React cabinet; unknown paths are client-side routes."""
    directory = settings.cabinet_dist
    index = directory / "index.html"
    if not index.is_file():
        return HTMLResponse(
            '<!doctype html><html lang="uk"><title>Кабінет</title>'
            "<body><h1>Кабінет тимчасово недоступний</h1>"
            "<p>Зберіть фронтенд: <code>npm run build</code> у каталозі "
            '<code>frontend</code>, або відкрийте <a href="/cabinet/legacy">'
            "попередню версію</a>.</p></body></html>",
            status_code=503,
            headers=PAGE_HEADERS,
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
    return HTMLResponse(page, headers=PAGE_HEADERS)
