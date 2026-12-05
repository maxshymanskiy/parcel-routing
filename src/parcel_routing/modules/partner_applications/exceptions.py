class ApplicationNotFound(Exception):
    """The requested partner application does not exist."""


class ApplicationStateChanged(Exception):
    """The application cannot be invited in its current state."""


class InviteUnavailable(Exception):
    """The invitation is invalid, expired, or already consumed."""


class OwnerLoginUnavailable(Exception):
    """The proposed owner email already belongs to an account."""


class InvalidInvitePassword(Exception):
    """The supplied password does not meet the length policy."""
