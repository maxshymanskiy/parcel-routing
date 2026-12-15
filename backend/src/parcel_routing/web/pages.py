"""HTML page templates and the headers they are served with."""

from html import escape
from pathlib import Path
from string import Template

from fastapi.responses import HTMLResponse

DIRECTORY = Path(__file__).parent
ASSETS = DIRECTORY / "assets"


def page_headers(frame_ancestors: str = "'none'") -> dict[str, str]:
    """Security headers of every HTML page; only the framing policy varies."""
    return {
        "Content-Security-Policy": f"frame-ancestors {frame_ancestors}",
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
    }


def render_page(
    name: str, *, frame_ancestors: str = "'none'", **context: str
) -> HTMLResponse:
    """Fill the ``$name`` placeholders of a page template with escaped values."""
    source = (DIRECTORY / "pages" / name).read_text(encoding="utf-8")
    output = Template(source).substitute(
        {key: escape(value, quote=True) for key, value in context.items()}
    )
    return HTMLResponse(output, headers=page_headers(frame_ancestors))
