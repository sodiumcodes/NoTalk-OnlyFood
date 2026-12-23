"""Errors raised by staff authentication and order management."""


class StaffError(Exception):
    """Base class for staff errors."""


class StaffAuthError(StaffError):
    """Staff login credentials are invalid."""


class StaffLoginDisabledError(StaffError):
    """JWT_SECRET_KEY is missing or too weak on this server, so no staff token can be issued."""


class InvalidStatusTransitionError(StaffError):
    """The requested order status change is not permitted."""
