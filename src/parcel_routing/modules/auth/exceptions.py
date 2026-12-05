class CabinetAccessUnavailable(Exception):
    """The account has no active membership in an enabled shop."""


class UnknownShopKey(Exception):
    """An enabled shop key is required."""


class ServiceAccessUnavailable(Exception):
    """The account has no permission to review partner applications."""


class ShopKeyManagementUnavailable(Exception):
    """The account is not the active owner of the shop."""


class ShopKeyStateChanged(Exception):
    """The requested action does not match the shop's current key state."""
