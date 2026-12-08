from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from pydantic import TypeAdapter
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.models import Shop
from parcel_routing.web.origin import BrowserOrigin

pytestmark = pytest.mark.anyio
CITY = "UA56060470010041018"
STORE_ORIGIN = "https://bookshop.example"
ROUTING_ORIGIN = "https://routing.example"


async def test_widget_uses_only_the_configured_parent_origin_f04(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from parcel_routing.core.config import settings

    shop = Shop(
        name="Widget test", integration_key_hash=str(uuid4()), access_enabled=True
    )
    session.add(shop)
    await session.flush()
    params = {"shop_id": str(shop.id), "city_katottg": CITY}
    assert (await transactional_client.get("/widget", params=params)).status_code == 404

    origin = TypeAdapter(BrowserOrigin).validate_python(STORE_ORIGIN)
    monkeypatch.setitem(settings.widget_origins, shop.id, origin)
    page = await transactional_client.get(
        "/widget",
        params=params | {"origin": "https://unregistered.example", "theme": "dark"},
    )
    assert page.status_code == 200
    assert page.headers["Content-Security-Policy"] == f"frame-ancestors {STORE_ORIGIN}"
    assert f'data-origin="{STORE_ORIGIN}"' in page.text
    assert 'data-mode="shop"' in page.text
    assert "unregistered.example" not in page.text
    assert 'href="/assets/widget.css"' in page.text
    assert 'href="/assets/browser.css"' not in page.text

    shop.access_enabled = False
    await session.flush()
    assert (await transactional_client.get("/widget", params=params)).status_code == 404


async def test_legacy_cabinet_shell_and_assets_are_served(app: FastAPI) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url=ROUTING_ORIGIN
    ) as client:
        page = await client.get("/cabinet/legacy")
        script = await client.get("/assets/cabinet.js")
        css = await client.get("/assets/cabinet.css")

    assert page.status_code == 200
    assert page.headers["Content-Security-Policy"] == "frame-ancestors 'none'"
    assert 'id="login-form"' in page.text
    assert 'id="cabinet-workspace"' in page.text
    for panel in ("accepted", "preparing", "batched"):
        assert f'id="{panel}-panel" class="workspace-panel"' in page.text
    for dialog in ("batch", "integration", "sent", "trial"):
        assert f'<dialog id="{dialog}-dialog"' in page.text
    assert script.status_code == css.status_code == 200


async def test_cabinet_serves_the_react_build_for_client_routes(
    app: FastAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_routing.core.config import settings

    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text(
        '<meta name="map-tiles" content="__MAP_TILES__"><div id="root"></div>',
        encoding="utf-8",
    )
    (tmp_path / "assets" / "index-abc.js").write_text("export {}", encoding="utf-8")
    monkeypatch.setattr(settings, "cabinet_dist", tmp_path)
    monkeypatch.setattr(settings, "cabinet_map_tiles", "https://tiles.example/{z}?a&b")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url=ROUTING_ORIGIN
    ) as client:
        root = await client.get("/cabinet")
        route = await client.get("/cabinet/batches/123")
        script = await client.get("/cabinet/assets/index-abc.js")
        missing = await client.get("/cabinet/assets/missing.js")
        escape = await client.get("/cabinet/assets/../index.html")

    for page in (root, route):
        assert page.status_code == 200
        assert page.headers["Content-Security-Policy"] == "frame-ancestors 'none'"
        assert page.headers["Cache-Control"] == "no-store"
        assert 'content="https://tiles.example/{z}?a&amp;b"' in page.text
    assert script.status_code == 200
    assert "immutable" in script.headers["Cache-Control"]
    assert missing.status_code == 404
    assert escape.status_code in (200, 404)
    assert "export" not in escape.text


async def test_cabinet_without_a_build_points_to_the_legacy_page(
    app: FastAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_routing.core.config import settings

    monkeypatch.setattr(settings, "cabinet_dist", tmp_path)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url=ROUTING_ORIGIN
    ) as client:
        page = await client.get("/cabinet/")

    assert page.status_code == 503
    assert 'href="/cabinet/legacy"' in page.text
