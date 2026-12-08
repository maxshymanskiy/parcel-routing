import os
from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
def app() -> FastAPI:
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("APP_CONFIG__CABINET_COOKIE_SECURE", "true")
        monkeypatch.setenv(
            "APP_CONFIG__DB__URL",
            os.getenv("TEST_DATABASE_URL")
            or "postgresql+psycopg://test@localhost:1/test",
        )
        from parcel_routing.main import app

    return app


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    database_url = os.getenv("TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("set TEST_DATABASE_URL to run the live schema checks")

    engine = create_async_engine(database_url)
    try:
        async with AsyncSession(engine) as session:
            yield session
    finally:
        await engine.dispose()


@pytest.fixture
async def transactional_client(
    app: FastAPI, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[httpx.AsyncClient]:
    from parcel_routing.db_helper import db_helper

    connection = await session.connection()

    async def request_session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(
            bind=connection, join_transaction_mode="create_savepoint"
        ) as scoped_session:
            yield scoped_session

    monkeypatch.setitem(
        app.dependency_overrides, db_helper.get_session, request_session
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="https://test"
    ) as client:
        yield client
