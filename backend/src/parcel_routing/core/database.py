"""The declarative base and database error helpers shared by all modules."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base of every ORM model; Alembic autogenerate reads its metadata."""


def violated_constraint(error: IntegrityError) -> str | None:
    """Name of the PostgreSQL constraint behind ``error``, if the driver reports it."""
    return getattr(getattr(error.orig, "diag", None), "constraint_name", None)
