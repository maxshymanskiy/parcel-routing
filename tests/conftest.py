import os
from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
def app() -> FastAPI:
    with pytest.MonkeyPatch.context() as monkeypatch:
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
