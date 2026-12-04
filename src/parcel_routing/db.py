from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from parcel_routing.config import DatabaseSettings


class DatabaseHelper:
    def __init__(self) -> None:
        self.session_factory = async_sessionmaker(
            autoflush=False, expire_on_commit=False
        )

    @asynccontextmanager
    async def open(self, settings: DatabaseSettings) -> AsyncIterator[None]:
        engine = create_async_engine(
            settings.url.get_secret_value(), echo=settings.echo
        )
        self.session_factory.configure(bind=engine)
        try:
            yield
        finally:
            self.session_factory.configure(bind=None)
            await engine.dispose()

    async def get_session(self) -> AsyncIterator[AsyncSession]:
        async with self.session_factory() as session:
            yield session


db_helper = DatabaseHelper()
SessionDep = Annotated[AsyncSession, Depends(db_helper.get_session)]
