import os
import subprocess
import sys
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from parcel_routing.delengine.snapshot import CarrierSnapshot, PointSnapshot, Snapshot
from parcel_routing.delengine.store import import_snapshot

pytestmark = pytest.mark.anyio
DATABASE_URL_SETTING = "APP_CONFIG__DB__URL"
TEST_DSN = "postgresql+psycopg://test:test@localhost:55991/test"
PICKUP_POINTS_URL = "/api/v1/pickup-points"
CATALOG_CITY = "UA00000000000000101"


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


@pytest.fixture
async def pickup_points_client(
    app: FastAPI, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[httpx.AsyncClient]:
    from parcel_routing.db_helper import db_helper

    async def use_test_session() -> AsyncIterator[AsyncSession]:
        yield session

    monkeypatch.setitem(
        app.dependency_overrides, db_helper.get_session, use_test_session
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://test"
    ) as client:
        yield client


@pytest.fixture
async def pickup_point_carriers(session: AsyncSession) -> tuple[str, str]:
    captured_at = datetime(2026, 12, 3, 21, 1, tzinfo=UTC)
    branch = PointSnapshot(
        "branch", "branch", "044", "вул. Центральна, 10%", True, (26.25, 50.62), None
    )
    locker = replace(
        branch,
        external_id="locker",
        point_type="locker",
        number="007",
        coordinates=None,
    )
    inactive = replace(branch, external_id="inactive", number="000", active=False)
    first = CarrierSnapshot(f"a-fixture-{uuid4()}", uuid4(), (branch, locker, inactive))
    second = CarrierSnapshot(
        f"b-fixture-{uuid4()}",
        uuid4(),
        (replace(branch, external_id="second-branch", address="вул. Інша, 1"),),
    )
    outside_city = replace(
        first, points=(replace(branch, external_id="outside-city", number="001"),)
    )

    await import_snapshot(session, Snapshot(captured_at, CATALOG_CITY, (first, second)))
    await import_snapshot(
        session, Snapshot(captured_at, "UA00000000000000102", (outside_city,))
    )
    return first.adapter_code, second.adapter_code


async def test_pickup_points_page_lists_active_city_points_f04(
    pickup_points_client: httpx.AsyncClient, pickup_point_carriers: tuple[str, str]
) -> None:
    first_carrier, second_carrier = pickup_point_carriers
    params = {"city_katottg": CATALOG_CITY, "limit": 2}
    first_page = await pickup_points_client.get(PICKUP_POINTS_URL, params=params)
    assert first_page.status_code == 200
    page = first_page.json()
    assert page["next_offset"] == 2
    locker, branch = page["items"]
    assert locker["number"] == "007"
    assert locker["point_type"] == "locker"
    assert locker["latitude"] is None
    assert locker["longitude"] is None
    assert branch == {
        "id": branch["id"],
        "carrier_code": first_carrier,
        "point_type": "branch",
        "number": "044",
        "address": "вул. Центральна, 10%",
        "latitude": 50.62,
        "longitude": 26.25,
    }

    second_page = await pickup_points_client.get(
        PICKUP_POINTS_URL, params=params | {"offset": page["next_offset"]}
    )
    assert second_page.status_code == 200
    page = second_page.json()
    assert page["next_offset"] is None
    (other_branch,) = page["items"]
    assert other_branch["carrier_code"] == second_carrier
    assert other_branch["id"] != branch["id"]


async def test_pickup_points_can_be_filtered_by_carrier_type_and_text_f04(
    pickup_points_client: httpx.AsyncClient, pickup_point_carriers: tuple[str, str]
) -> None:
    first_carrier, second_carrier = pickup_point_carriers
    base_params = {"city_katottg": CATALOG_CITY}

    for filters, expected in (
        (
            {"carrier_code": first_carrier, "point_type": "locker", "q": "  цЕНТР  "},
            [(first_carrier, "007")],
        ),
        ({"q": "044"}, [(first_carrier, "044"), (second_carrier, "044")]),
        ({"q": "%"}, [(first_carrier, "007"), (first_carrier, "044")]),
        ({"carrier_code": second_carrier, "point_type": "locker"}, []),
    ):
        response = await pickup_points_client.get(
            PICKUP_POINTS_URL, params=base_params | filters
        )
        assert response.status_code == 200
        page = response.json()
        assert page["next_offset"] is None
        assert [
            (item["carrier_code"], item["number"]) for item in page["items"]
        ] == expected


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({}, "city_katottg"),
        ({"city_katottg": "rivne"}, "city_katottg"),
        ({"city_katottg": CATALOG_CITY, "limit": 101}, "limit"),
        ({"city_katottg": CATALOG_CITY, "offset": -1}, "offset"),
        ({"city_katottg": CATALOG_CITY, "point_type": "office"}, "point_type"),
        ({"city_katottg": CATALOG_CITY, "q": "\0"}, "q"),
    ],
)
async def test_pickup_points_rejects_invalid_filters_f04(
    app: FastAPI, params: dict[str, str | int], field: str
) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://test"
    ) as client:
        response = await client.get(PICKUP_POINTS_URL, params=params)

    assert response.status_code == 422
    assert any(error["loc"] == ["query", field] for error in response.json()["detail"])
