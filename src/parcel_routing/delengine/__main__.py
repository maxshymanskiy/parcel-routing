import argparse
import asyncio
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker

from parcel_routing.config import get_settings
from parcel_routing.db import create_database_engine
from parcel_routing.delengine.parse import load_snapshot
from parcel_routing.delengine.snapshot import Snapshot, SnapshotError
from parcel_routing.delengine.store import import_snapshot


async def save_snapshot(snapshot: Snapshot) -> int:
    engine = create_database_engine(get_settings().db)
    try:
        session_factory = async_sessionmaker(
            engine, autoflush=False, expire_on_commit=False
        )
        async with session_factory.begin() as session:
            return await import_snapshot(session, snapshot)
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Import a DelEngine pickup-point snapshot."
    )
    parser.add_argument(
        "snapshot", type=Path, help="Path to a snapshot bundle in JSON format"
    )
    args = parser.parse_args(argv)

    try:
        snapshot = load_snapshot(args.snapshot)
        changed = asyncio.run(save_snapshot(snapshot))
    except SnapshotError as error:
        parser.exit(1, f"Import failed: {error}\n")
    except ValidationError:
        parser.exit(
            1, "Import failed: check APP_CONFIG__DB__URL in the environment or .env.\n"
        )
    except SQLAlchemyError, ValueError:
        parser.exit(
            1,
            "Import failed: check the database connection and apply Alembic migrations.\n",
        )

    print(f"{snapshot.city_katottg}: {changed} pickup point(s) inserted or updated.")


if __name__ == "__main__":
    main()
