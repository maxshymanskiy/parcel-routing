import os
from pathlib import Path
from typing import Annotated

import httpx
import pytest
from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from parcel_routing.db import get_session
from parcel_routing.main import app, lifespan

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_health_does_not_require_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+psycopg://test:test@127.0.0.1:1/test"
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client,
    ):
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_lifespan_uses_configured_database_url_and_disposes_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+psycopg://test:test@localhost:59999/test"
    )
    original_dispose = AsyncEngine.dispose
    disposed_engines: list[AsyncEngine] = []

    async def track_dispose(engine: AsyncEngine) -> None:
        await original_dispose(engine)
        disposed_engines.append(engine)

    monkeypatch.setattr(AsyncEngine, "dispose", track_dispose)

    async with app.router.lifespan_context(app):
        engine = app.state.session_factory.kw["bind"]
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.url.port == 59999
        assert disposed_engines == []

    assert disposed_engines == [engine]


async def test_lifespan_loads_database_url_from_local_env_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "DATABASE_URL=postgresql+psycopg://test:test@localhost:55991/test\n"
        "APP_PORT=8000\n",
        encoding="utf-8",
    )

    async with app.router.lifespan_context(app):
        engine = app.state.session_factory.kw["bind"]
        assert engine.url.port == 55991


async def test_session_is_shared_within_each_request_and_isolated_between_requests() -> (
    None
):
    app_with_sessions = FastAPI(lifespan=lifespan)
    seen_sessions: list[tuple[AsyncSession, AsyncSession]] = []

    @app_with_sessions.get("/session")
    async def session_endpoint(
        session: Annotated[AsyncSession, Depends(get_session)],
        repeated_session: Annotated[AsyncSession, Depends(get_session)],
    ) -> None:
        seen_sessions.append((session, repeated_session))

    async with (
        app_with_sessions.router.lifespan_context(app_with_sessions),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app_with_sessions), base_url="http://test"
        ) as client,
    ):
        assert (await client.get("/session")).status_code == 200
        assert (await client.get("/session")).status_code == 200

    first_request, second_request = seen_sessions
    assert first_request[0] is first_request[1]
    assert second_request[0] is second_request[1]
    assert first_request[0] is not second_request[0]


async def test_request_session_can_query_postgis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("set TEST_DATABASE_URL to run the live PostGIS check")
    monkeypatch.setenv("DATABASE_URL", database_url)
    app_with_postgis = FastAPI(lifespan=lifespan)

    @app_with_postgis.get("/postgis-version")
    async def postgis_version(
        session: Annotated[AsyncSession, Depends(get_session)],
    ) -> str:
        return (await session.execute(text("SELECT PostGIS_Version()"))).scalar_one()

    async with (
        app_with_postgis.router.lifespan_context(app_with_postgis),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app_with_postgis), base_url="http://test"
        ) as client,
    ):
        response = await client.get("/postgis-version")

    assert response.status_code == 200
    assert response.json()
