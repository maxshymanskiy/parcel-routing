"""The partner documentation built by VitePress."""

from fastapi import Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from parcel_routing.core.config import settings


async def serve_documentation(path: str, request: Request) -> Response:
    """Serve a built documentation file, or a 503 page if the build is missing."""
    directory = settings.docs_dist
    if not directory.is_dir():
        return HTMLResponse(
            '<!doctype html><html lang="uk"><title>Документація</title>'
            "<body><h1>Документація тимчасово недоступна</h1>"
            '<p><a href="/#quick-start">Швидкий старт</a></p></body></html>',
            status_code=503,
        )
    return await StaticFiles(directory=directory, html=True).get_response(
        path, request.scope
    )
