from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from parcel_routing.config import DatabaseSettings


def create_database_engine(settings: DatabaseSettings) -> AsyncEngine:
    return create_async_engine(settings.url.get_secret_value(), echo=settings.echo)


class DatabaseHelper:
    def __init__(self, settings: DatabaseSettings) -> None:
        self.engine = create_database_engine(settings)
        self.session_factory = async_sessionmaker(
            self.engine, autoflush=False, expire_on_commit=False
        )

    async def dispose(self) -> None:
        await self.engine.dispose()


def get_database(request: Request) -> DatabaseHelper:
    return request.app.state.database


async def get_session(
    database: Annotated[DatabaseHelper, Depends(get_database)],
) -> AsyncIterator[AsyncSession]:
    async with database.session_factory() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]
