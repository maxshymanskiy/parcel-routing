class CabinetAccessUnavailable(Exception):
    """The account has no active membership in an enabled shop."""


class UnknownShopKey(Exception):
    """An enabled shop key is required."""
