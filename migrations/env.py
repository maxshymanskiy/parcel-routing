import asyncio

from alembic import context
from sqlalchemy import Connection, pool, text
from sqlalchemy.ext.asyncio import create_async_engine

from parcel_routing.config import Settings
from parcel_routing.models import Base


def run_migrations(connection: Connection) -> None:
    # PostGIS and its optional extensions own tables on the search path.
    extension_tables = set(
        connection.scalars(
            text("""
                SELECT relation.relname
                FROM pg_catalog.pg_class AS relation
                JOIN pg_catalog.pg_depend AS dependency ON dependency.objid = relation.oid
                WHERE dependency.classid = 'pg_catalog.pg_class'::regclass
                  AND dependency.refclassid = 'pg_catalog.pg_extension'::regclass
                  AND dependency.deptype = 'e'
                  AND pg_catalog.pg_table_is_visible(relation.oid)
            """)
        )
    )

    def include_name(
        name: str | None, type_: str, _parent_names: dict[str, str | None]
    ) -> bool:
        return type_ != "table" or name not in extension_tables

    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        include_name=include_name,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations(url: str) -> None:
    engine = create_async_engine(url, poolclass=pool.NullPool)
    try:
        async with engine.begin() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


url = Settings().db.url.get_secret_value()
if context.is_offline_mode():
    context.configure(url=url, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(run_async_migrations(url))
