import os
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from parcel_routing.db import SessionDep, db_helper
from parcel_routing.main import app, lifespan

pytestmark = pytest.mark.anyio
DATABASE_URL_SETTING = "APP_CONFIG__DB__URL"


@pytest.fixture(autouse=True)
def configure_test_database(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(
        DATABASE_URL_SETTING, "postgresql+psycopg://test:test@127.0.0.1:1/test"
    )


async def test_health_does_not_connect_to_database() -> None:
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client,
    ):
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_startup_requires_a_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(DATABASE_URL_SETTING)

    with pytest.raises(ValidationError) as error:
        async with app.router.lifespan_context(app):
            pytest.fail("The application started without database settings")

    assert error.value.errors()[0]["loc"] == ("db",)


async def test_lifespan_loads_current_settings_on_each_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for port in (55990, 55991):
        monkeypatch.setenv(
            DATABASE_URL_SETTING, f"postgresql+psycopg://test@localhost:{port}/test"
        )
        async with (
            app.router.lifespan_context(app),
            db_helper.session_factory() as session,
        ):
            engine = session.bind
            assert isinstance(engine, AsyncEngine)
            assert engine.url.port == port


async def test_lifespan_uses_configured_database_url_and_disposes_engine(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        DATABASE_URL_SETTING, "postgresql+psycopg://test:test@localhost:59999/test"
    )
    original_dispose = AsyncEngine.dispose
    disposed_engines: list[AsyncEngine] = []

    async def track_dispose(engine: AsyncEngine) -> None:
        await original_dispose(engine)
        disposed_engines.append(engine)

    monkeypatch.setattr(AsyncEngine, "dispose", track_dispose)

    async with app.router.lifespan_context(app):
        async with db_helper.session_factory() as session:
            engine = session.bind
        assert isinstance(engine, AsyncEngine)
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.url.port == 59999
        assert disposed_engines == []

    assert disposed_engines == [engine]
    async with db_helper.session_factory() as session:
        assert session.bind is None


@pytest.mark.parametrize("startup_directory", [".", "src"])
async def test_lifespan_loads_database_url_from_local_env_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, startup_directory: str
) -> None:
    monkeypatch.delenv(DATABASE_URL_SETTING)
    (tmp_path / ".env").write_text(
        "APP_CONFIG__DB__URL=postgresql+psycopg://test:test@localhost:55991/test\n"
        "POSTGRES_PORT=55432\n",
        encoding="utf-8",
    )
    working_directory = tmp_path / startup_directory
    working_directory.mkdir(exist_ok=True)
    monkeypatch.chdir(working_directory)

    async with app.router.lifespan_context(app), db_helper.session_factory() as session:
        engine = session.bind
        assert isinstance(engine, AsyncEngine)
        assert engine.url.port == 55991


async def test_session_is_shared_and_closed_per_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_with_sessions = FastAPI(lifespan=lifespan)
    seen_sessions: list[tuple[AsyncSession, AsyncSession]] = []
    closed_sessions: list[AsyncSession] = []
    original_close = AsyncSession.close

    async def track_close(session: AsyncSession) -> None:
        await original_close(session)
        closed_sessions.append(session)

    monkeypatch.setattr(AsyncSession, "close", track_close)

    @app_with_sessions.get("/session")
    async def session_endpoint(
        session: SessionDep,
        repeated_session: SessionDep,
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
    assert closed_sessions == [first_request[0], second_request[0]]


async def test_request_session_can_query_postgis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("set TEST_DATABASE_URL to run the live PostGIS check")
    monkeypatch.setenv(DATABASE_URL_SETTING, database_url)
    app_with_postgis = FastAPI(lifespan=lifespan)

    @app_with_postgis.get("/postgis-version")
    async def postgis_version(
        session: SessionDep,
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
