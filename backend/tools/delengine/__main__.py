"""Command line: import a DelEngine snapshot file into the catalog."""

import argparse
import asyncio
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from tools.delengine.parse import load_snapshot
from tools.delengine.snapshot import Snapshot, SnapshotError
from tools.delengine.store import import_snapshot


async def save_snapshot(snapshot: Snapshot) -> int:
    """Import ``snapshot`` in one transaction and return the changed point count."""
    from parcel_routing.db_helper import db_helper

    try:
        async with db_helper.factory_session.begin() as session:
            return await import_snapshot(session, snapshot)
    finally:
        await db_helper.engine.dispose()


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
