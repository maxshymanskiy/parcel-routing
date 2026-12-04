import asyncio
from logging.config import fileConfig

from alembic import context
from alembic.util import CommandError
from geoalchemy2.alembic_helpers import render_item
from pydantic import ValidationError
from sqlalchemy import pool, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from parcel_routing.batch_planning.models import Base
from parcel_routing.shipment_registration import models as _shipment_models  # noqa: F401

try:
    from parcel_routing.config import settings
except ValidationError:
    raise CommandError(
        "Set APP_CONFIG__DB__URL in the environment or in this checkout's .env. "
        "For local development, copy .env.example to .env if the file is missing."
    ) from None

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config
config.set_main_option("sqlalchemy.url", str(settings.db.url).replace("%", "%%"))

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# add your model's MetaData object here
# for 'autogenerate' support
target_metadata = Base.metadata

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    extension_tables: set[str] | None = None

    def include_name(
        name: str | None, type_: str, _parent_names: dict[str, str | None]
    ) -> bool:
        nonlocal extension_tables
        if type_ != "table":
            return True

        if extension_tables is None:
            # PostgreSQL extensions own tables on the search path.
            extension_tables = set(
                connection.scalars(
                    text("""
                        SELECT relation.relname
                        FROM pg_catalog.pg_class AS relation
                        JOIN pg_catalog.pg_depend AS dependency
                          ON dependency.objid = relation.oid
                        WHERE dependency.classid = 'pg_catalog.pg_class'::regclass
                          AND dependency.refclassid = 'pg_catalog.pg_extension'::regclass
                          AND dependency.deptype = 'e'
                          AND pg_catalog.pg_table_is_visible(relation.oid)
                    """)
                )
            )
        return name not in extension_tables

    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_name=include_name,
        render_item=render_item,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """In this scenario we need to create an Engine
    and associate a connection with the context.

    """

    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""

    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
