import re
from typing import Annotated

from pydantic import AfterValidator, AnyHttpUrl

_HOST = re.compile(r"[a-zA-Z0-9.-]+|\[[a-fA-F0-9:]+\]")


def validate_origin(url: AnyHttpUrl) -> AnyHttpUrl:
    if (
        url.path not in ("", "/", None)
        or url.query is not None
        or url.fragment is not None
        or url.username is not None
        or url.password is not None
        or url.host is None
        or _HOST.fullmatch(url.host) is None
    ):
        raise ValueError("Expected an HTTP or HTTPS origin")
    return url


type BrowserOrigin = Annotated[AnyHttpUrl, AfterValidator(validate_origin)]
