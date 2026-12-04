import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

pytestmark = pytest.mark.anyio
DATABASE_URL_SETTING = "APP_CONFIG__DB__URL"
TEST_DSN = "postgresql+psycopg://test:test@localhost:55991/test"


@pytest.fixture(scope="module")
def app() -> FastAPI:
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv(
            DATABASE_URL_SETTING, os.getenv("TEST_DATABASE_URL") or TEST_DSN
        )
        from parcel_routing.main import app

    return app


async def test_health_does_not_connect_to_database(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unexpected_connection(_engine: AsyncEngine) -> None:
        pytest.fail("The health endpoint must not connect to the database")

    monkeypatch.setattr(AsyncEngine, "connect", unexpected_connection)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client,
    ):
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def import_app(
    cwd: Path, database_url: str | None = None
) -> subprocess.CompletedProcess[str]:
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.upper().startswith("APP_CONFIG__")
    }
    if database_url is not None:
        environment[DATABASE_URL_SETTING] = database_url

    return subprocess.run(
        [
            sys.executable,
            "-c",
            "import parcel_routing.main as main; print(main.db_helper.engine.url.port)",
        ],
        cwd=cwd,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )


@pytest.mark.parametrize(
    ("database_url", "error"),
    [(None, "Field required"), ("sqlite:///test.db", "URL scheme should be")],
)
def test_app_requires_a_postgres_dsn(
    tmp_path: Path, database_url: str | None, error: str
) -> None:
    result = import_app(tmp_path, database_url)

    assert result.returncode != 0
    assert error in result.stderr
    if database_url is not None:
        assert database_url not in result.stderr


async def test_session_factory_binding_and_engine_disposal(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_routing.db_helper import db_helper

    original_dispose = AsyncEngine.dispose
    disposed_engines: list[AsyncEngine] = []

    async def track_dispose(engine: AsyncEngine) -> None:
        await original_dispose(engine)
        disposed_engines.append(engine)

    monkeypatch.setattr(AsyncEngine, "dispose", track_dispose)

    async with db_helper.factory_session() as session:
        assert session.bind is db_helper.engine

    async with app.router.lifespan_context(app):
        assert disposed_engines == []

    assert disposed_engines == [db_helper.engine]
    async with db_helper.factory_session() as session:
        assert session.bind is db_helper.engine


@pytest.mark.parametrize("startup_directory", [".", "src"])
def test_app_loads_database_url_from_local_env_file(
    tmp_path: Path, startup_directory: str
) -> None:
    (tmp_path / ".env").write_text(
        f"{DATABASE_URL_SETTING}={TEST_DSN}\nPOSTGRES_PORT=55432\n",
        encoding="utf-8",
    )
    working_directory = tmp_path / startup_directory
    working_directory.mkdir(exist_ok=True)
    result = import_app(working_directory)

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "55991"


async def test_session_is_shared_and_closed_per_request(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from parcel_routing.dependencies import SessionDep

    app_with_sessions = FastAPI(lifespan=app.router.lifespan_context)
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


async def test_request_session_can_query_postgis(app: FastAPI) -> None:
    from parcel_routing.dependencies import SessionDep

    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("set TEST_DATABASE_URL to run the live PostGIS check")
    app_with_postgis = FastAPI(lifespan=app.router.lifespan_context)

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
