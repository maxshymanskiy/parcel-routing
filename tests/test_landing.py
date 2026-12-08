from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from pydantic import TypeAdapter

from parcel_routing.shared.origin import BrowserOrigin

pytestmark = pytest.mark.anyio


async def test_public_landing_links_to_configured_demo_and_application_f30(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_routing.core.config import settings

    origin = TypeAdapter(BrowserOrigin).validate_python("https://bookshop.example")
    monkeypatch.setattr(settings, "demo_store_origin", origin)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="https://routing.example"
    ) as client:
        page = await client.get("/")
        script = await client.get("/assets/landing.js")

    assert page.status_code == script.status_code == 200
    assert page.headers["content-security-policy"] == "frame-ancestors 'none'"
    assert 'href="https://bookshop.example/demo"' in page.text
    assert 'href="/docs/"' in page.text
    assert "Обговорити підключення" in page.text
    assert "delivery_id" in page.text
    assert "/api/v1/partner-applications" in page.text + script.text


async def test_landing_links_to_demo_guide_without_a_storefront(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_routing.core.config import settings

    monkeypatch.setattr(settings, "demo_store_origin", None)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="https://routing.example"
    ) as client:
        page = await client.get("/")

    assert page.status_code == 200
    assert 'href="/docs/browser-demo.html"' in page.text


async def test_public_vitepress_build_and_api_auth_f30(
    app: FastAPI, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_routing.core.config import settings

    build = tmp_path / "dist"
    build.mkdir()
    (build / "index.html").write_text("<h1>Partner documentation</h1>")
    (build / "partner-api.html").write_text("<h1>Partner API</h1>")
    assets = build / "assets"
    assets.mkdir()
    (assets / "app.js").write_text("export const docs = true;")
    (tmp_path / "internal.md").write_text("Synthetic unpublished source.")
    monkeypatch.setattr(settings, "docs_dist", build)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="https://routing.example"
    ) as client:
        result = await client.get("/docs")
        assert result.is_redirect and result.headers["location"].endswith("/docs/")
        assert "Partner documentation" in (await client.get("/docs/")).text
        assert "Partner API" in (await client.get("/docs/partner-api.html")).text
        assert (await client.head("/docs/assets/app.js")).status_code == 200
        assert (await client.get("/docs/internal.md")).status_code == 404
        assert "Swagger UI" in (await client.get("/api/docs")).text
        assert (await client.get("/api/v1/cabinet/orders")).status_code == 401
        assert (
            await client.post(
                "/api/v1/orders/cancellations",
                json={
                    "external_order_id": "SYNTHETIC-1",
                },
            )
        ).status_code == 401


async def test_landing_embeds_a_read_only_widget_preview(app: FastAPI) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="https://routing.example"
    ) as client:
        landing = await client.get("/")
        preview = await client.get(
            "/widget/preview", params={"city_katottg": "UA56060470010041018"}
        )
        invalid = await client.get("/widget/preview", params={"city_katottg": "Rivne"})

    assert 'src="/widget/preview?city_katottg=UA56060470010041018"' in landing.text
    assert preview.status_code == 200
    assert preview.headers["content-security-policy"] == "frame-ancestors 'self'"
    assert 'data-mode="preview"' in preview.text
    assert 'data-shop=""' in preview.text
    assert invalid.status_code == 422
