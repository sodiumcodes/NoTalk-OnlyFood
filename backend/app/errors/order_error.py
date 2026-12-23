"""Errors raised while placing, reading, or cancelling orders."""


class OrderError(Exception):
    """Base class for order errors."""


class OrderNotFoundError(OrderError):
    """The order does not exist (or is outside the caller's cafe)."""


class OrderForbiddenError(OrderError):
    """The order access token is missing or wrong."""


class OrderCancelError(OrderError):
    """The order can no longer be cancelled."""


class OrderAllergyEditError(OrderError):
    """The allergies on the order can no longer be changed."""


class EmptyCartError(OrderError):
    """Checkout was attempted with an empty cart."""


class ItemUnavailableError(OrderError):
    """Cart items can no longer be ordered. Carries the cart so the client can show which lines to remove."""

    def __init__(self, current_cart):
        self.current_cart = current_cart
        names = ", ".join(line.name for line in current_cart.unavailable_lines)
        verb, them = ("is", "it") if len(current_cart.unavailable_lines) == 1 else ("are", "them")
        super().__init__(f"Sorry, {names} {verb} no longer available. Please remove {them} from your cart to continue.")


class IdempotencyConflictError(OrderError):
    """An idempotency key was reused with a different request."""


class TableInUseError(OrderError):
    """Another customer has an open dine-in order at this table."""

    def __init__(self, table_number: int):
        self.table_number = table_number
        super().__init__(f"Table {table_number} is already in use. Please check your table number.")
