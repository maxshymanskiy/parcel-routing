"""A shop's path from application to an active account.

An application starts pending. An operator invites it, which stores the hash of a
one-time token. Accepting the invitation creates the shop and its owner account
and clears the token, in one transaction.
"""

from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from uuid import UUID

from fastapi_users import exceptions, schemas
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.core.database import violated_constraint
from parcel_routing.core.security import hash_shop_key
from parcel_routing.modules.auth.models import Shop, ShopMember
from parcel_routing.modules.auth.repository import AuthRepository
from parcel_routing.modules.auth.users import staff_user_manager

from .exceptions import (
    ApplicationNotFound,
    ApplicationStateChanged,
    InvalidInvitePassword,
    InviteUnavailable,
    OwnerLoginUnavailable,
)
from .repository import (
    create_application,
    list_applications,
    lock_application,
    lock_application_by_invite,
)
from .schemas import (
    ApplicationReview,
    ApplicationReviewPage,
    InviteAcceptance,
    InviteReceipt,
    InviteRequest,
    PartnerApplicationInput,
    PartnerApplicationReceipt,
)

#: How long an invitation token can be accepted.
INVITE_LIFETIME = timedelta(days=7)


class PartnerApplicationService:
    """Operations on partner applications."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def submit(self, data: PartnerApplicationInput) -> PartnerApplicationReceipt:
        async with self.session.begin():
            application = await create_application(self.session, data)
            return PartnerApplicationReceipt(
                id=application.id, status=application.status
            )

    async def review_queue(self, *, limit: int, offset: int) -> ApplicationReviewPage:
        rows = await list_applications(self.session, limit=limit + 1, offset=offset)
        return ApplicationReviewPage(
            items=[ApplicationReview.model_validate(row) for row in rows[:limit]],
            next_offset=offset + limit if len(rows) > limit else None,
        )

    async def issue_invite(
        self, application_id: UUID, data: InviteRequest
    ) -> InviteReceipt:
        """Create an invitation token valid for :data:`INVITE_LIFETIME`.

        A pending application is invited; with ``resend``, an already invited one gets
        a new token that replaces the old one. The token is returned only here.
        """
        application = await lock_application(self.session, application_id)
        if application is None:
            raise ApplicationNotFound
        expected_status = "invited" if data.resend else "pending"
        if application.status != expected_status:
            raise ApplicationStateChanged

        if (
            await AuthRepository(self.session).staff_by_login(application.email)
            is not None
        ):
            raise OwnerLoginUnavailable

        token = token_urlsafe(32)
        expires_at = datetime.now(UTC) + INVITE_LIFETIME
        application.checkout_origin = str(data.checkout_origin).rstrip("/")
        application.invite_token_hash = hash_shop_key(token)
        application.invite_expires_at = expires_at
        application.status = "invited"
        await self.session.commit()
        return InviteReceipt(token=token, expires_at=expires_at)

    async def accept_invite(self, data: InviteAcceptance) -> None:
        """Consume an invitation: create the owner account and the shop.

        Everything is rolled back, and the token stays valid, if the password is
        rejected or the login is taken.
        """
        token = data.token.get_secret_value()
        if len(token) != 43:
            raise InviteUnavailable

        try:
            async with self.session.begin():
                application = await lock_application_by_invite(
                    self.session, hash_shop_key(token)
                )
                if (
                    application is None
                    or application.invite_expires_at is None
                    or application.invite_expires_at <= datetime.now(UTC)
                ):
                    raise InviteUnavailable

                password = data.password.get_secret_value()
                if not 12 <= len(password) <= 128:
                    raise InvalidInvitePassword

                owner = await staff_user_manager(self.session).create(
                    schemas.BaseUserCreate(email=application.email, password=password),
                    safe=True,
                )
                shop = Shop(
                    name=application.shop_name,
                    access_enabled=True,
                    widget_origin=application.checkout_origin,
                )
                self.session.add(shop)
                await self.session.flush()
                self.session.add(
                    ShopMember(
                        shop_id=shop.id, account_id=owner.id, role="owner", active=True
                    )
                )
                application.shop_id = shop.id
                application.status = "active"
                application.invite_token_hash = None
                application.invite_expires_at = None
        except exceptions.UserAlreadyExists as error:
            raise OwnerLoginUnavailable from error
        except IntegrityError as error:
            if violated_constraint(error) != "uq_staff_account_login":
                raise
            raise OwnerLoginUnavailable from error
