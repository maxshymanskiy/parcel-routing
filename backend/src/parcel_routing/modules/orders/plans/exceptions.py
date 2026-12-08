class PlanningConflict(Exception):
    """The requested planning action is not allowed for the current batch state."""


class PlanVersionNotFound(Exception):
    """The requested plan version is not visible in this batch."""


class IncompletePlan(Exception):
    """A confirmed plan requires an assignment for every working parcel."""


class CoverageAcknowledgementRequired(Exception):
    """The manager must acknowledge that tariff coverage is incomplete."""
