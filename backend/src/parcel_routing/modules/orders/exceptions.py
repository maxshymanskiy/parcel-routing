"""Errors of the order flow, raised by the service and mapped to HTTP elsewhere."""


class WorkOrderNotFound(Exception):
    """The requested purchase is not visible in this shop."""


class OrderNotInPreparation(Exception):
    """The current order state does not allow this packing operation."""


class PackingRevisionConflict(Exception):
    """The saved set of parcels has changed since it was read."""


class InvalidCurrentParcel(Exception):
    """A submitted parcel ID is foreign, inactive, or repeated."""


class OrderNotReadyForHandover(Exception):
    """Only a current order in a batch can be handed over."""


class InvalidHandoverParcel(Exception):
    """The selected box is not an active box of this order."""


class DeliverySelectionUnavailable(Exception):
    """The delivery selection cannot be consumed by this shop."""


class OrderConflict(Exception):
    """The external number already belongs to a different submission."""


class OrderProtectionUnavailable(Exception):
    """Order data protection is not configured."""


class DraftSelectionUnavailable(Exception):
    """The shop or pickup point cannot be used for a delivery draft."""


class OrderContactNotFound(Exception):
    """The scoped order has no stored contact."""


class OrderContactUnavailable(Exception):
    """The stored contact cannot be securely read."""
