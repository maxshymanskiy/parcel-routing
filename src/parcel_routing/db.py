from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends
from pydantic import PostgresDsn
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from parcel_routing.config import settings


class DB:
    def __init__(self, url: PostgresDsn, echo: bool = False) -> None:
        self.engine: AsyncEngine = create_async_engine(str(url), echo=echo)
        self.factory_session = async_sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )

    async def get_session(self) -> AsyncIterator[AsyncSession]:
        async with self.factory_session() as session:
            yield session


db = DB(url=settings.db.url, echo=settings.db.echo)
SessionDep = Annotated[AsyncSession, Depends(db.get_session)]
