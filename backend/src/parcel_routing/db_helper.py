"""The async engine and session factory.

The module builds one :data:`db_helper` at import time from the database settings.
Sessions do not autoflush and keep objects usable after commit.
"""

from collections.abc import AsyncIterator

from pydantic import PostgresDsn
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from parcel_routing.core.config import DatabaseSettings


class DatabaseHelper:
    def __init__(
        self,
        url: PostgresDsn,
        echo: bool = False,
    ) -> None:
        self.engine: AsyncEngine = create_async_engine(
            url=str(url),
            echo=echo,
        )
        self.factory_session = async_sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )

    async def get_session(self) -> AsyncIterator[AsyncSession]:
        """Yield one session per request; leaving the block closes it."""
        async with self.factory_session() as session:
            yield session


database_settings = DatabaseSettings()  # type: ignore[call-arg]
db_helper = DatabaseHelper(url=database_settings.url, echo=database_settings.echo)
