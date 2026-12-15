"""Cookie transport, password hashing and shop-key hashing.

Shop keys and invitation tokens are random 256-bit values, so a plain SHA-256
digest is enough to store them; only the digest is kept in the database.
"""

from hashlib import sha256

from fastapi.security import HTTPBearer
from fastapi_users.authentication import CookieTransport
from fastapi_users.password import PasswordHelper

password_helper = PasswordHelper()
partner_bearer = HTTPBearer(auto_error=False)


def session_cookie(
    *, name: str, lifetime: int, path: str, secure: bool
) -> CookieTransport:
    return CookieTransport(
        cookie_name=name,
        cookie_max_age=lifetime,
        cookie_path=path,
        cookie_secure=secure,
    )


def hash_shop_key(key: str) -> str:
    """Hex SHA-256 of a shop key or invitation token, as stored in the database."""
    return sha256(key.encode()).hexdigest()
