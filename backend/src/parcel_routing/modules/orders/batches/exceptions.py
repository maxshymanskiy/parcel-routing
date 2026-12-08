class BatchNotFound(Exception):
    """The batch does not belong to the current shop."""


class BatchRevisionConflict(Exception):
    """The batch has changed since it was read."""


class BatchClosed(Exception):
    """The batch no longer accepts changes."""


class BatchOrderNotFound(Exception):
    """A requested order is unavailable in the current shop or batch."""


class OrderNotReady(Exception):
    """The whole order needs at least one measured box to join a batch."""


class OrderAlreadyInBatch(Exception):
    """An order cannot belong to a second batch."""


class OrderRouteLocked(Exception):
    """Release the route before returning an order to preparation."""


class OrderAlreadyHandedOver(Exception):
    """Handed-over boxes must stay in the order's history."""
