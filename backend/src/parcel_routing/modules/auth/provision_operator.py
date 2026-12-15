"""Provision a separate service operator account using a password prompt."""

import argparse
import asyncio
from getpass import getpass

from fastapi_users import exceptions, schemas
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from parcel_routing.core.database import violated_constraint
from parcel_routing.db_helper import db_helper

from .users import staff_user_manager


async def provision_operator(email: str, password: str) -> None:
    """Create a staff account with the service-operator flag in one transaction."""
    try:
        async with db_helper.factory_session.begin() as session:
            user = schemas.BaseUserCreate(email=email, password=password)
            account = await staff_user_manager(session).create(user, safe=True)
            account.is_service_operator = True
    finally:
        await db_helper.engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    args = parser.parse_args()
    password = getpass("Password (12–128 characters): ")
    if not 12 <= len(password) <= 128:
        parser.error("use a password between 12 and 128 characters")
    if password != getpass("Confirm password: "):
        parser.error("passwords do not match")
    try:
        asyncio.run(provision_operator(args.email, password))
    except ValidationError:
        parser.error("provide a valid email address")
    except exceptions.UserAlreadyExists:
        parser.error("an account with this email already exists")
    except IntegrityError as error:
        if violated_constraint(error) != "uq_staff_account_login":
            raise
        parser.error("an account with this email already exists")


if __name__ == "__main__":
    main()
