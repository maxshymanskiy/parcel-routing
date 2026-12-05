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
    return sha256(key.encode()).hexdigest()
