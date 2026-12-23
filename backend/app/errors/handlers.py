"""Single place that maps domain errors to HTTP responses."""
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.errors import cart_error, menu_error, order_error, session_error, staff_error

# Most specific classes first: lookup walks this list in order.
STATUS_BY_ERROR: list[tuple[type[Exception], int]] = [
    (session_error.InvalidCafeError, 404),
    (session_error.SessionNotFoundError, 404),
    (session_error.SessionExpiredError, 410),
    (session_error.SessionCompletedError, 409),
    (session_error.SessionClosedError, 409),
    (menu_error.MenuItemNotFoundError, 404),
    (cart_error.StaleCartError, 409),
    (cart_error.CartValidationError, 400),
    (order_error.OrderNotFoundError, 404),
    (order_error.OrderForbiddenError, 403),
    (order_error.EmptyCartError, 422),
    (order_error.ItemUnavailableError, 409),
    (order_error.IdempotencyConflictError, 409),
    (order_error.OrderCancelError, 409),
    (order_error.OrderAllergyEditError, 409),
    (order_error.TableInUseError, 409),
    (staff_error.StaffAuthError, 401),
    (staff_error.StaffLoginDisabledError, 503),
    (staff_error.InvalidStatusTransitionError, 409),
]


def _detail(exc: Exception):
    # Stale carts return the latest cart so the client can reconcile.
    if isinstance(exc, cart_error.StaleCartError):
        return exc.current_cart.model_dump(mode="json")
    # Structured so the client can show which lines to remove without a second request.
    if isinstance(exc, order_error.ItemUnavailableError):
        cart = exc.current_cart.model_dump(mode="json")
        return {
            "code": "item_unavailable",
            "message": str(exc),
            "unavailable_items": cart["unavailable_lines"],
            "cart": cart,
        }
    if isinstance(exc, order_error.TableInUseError):
        return {"code": "table_in_use", "message": str(exc), "table_number": exc.table_number}
    return str(exc)


def _domain_error_handler(request: Request, exc: Exception) -> JSONResponse:
    status = next(code for cls, code in STATUS_BY_ERROR if isinstance(exc, cls))
    return JSONResponse(status_code=status, content={"detail": _detail(exc)})


def register_exception_handlers(app: FastAPI) -> None:
    for cls, _ in STATUS_BY_ERROR:
        app.add_exception_handler(cls, _domain_error_handler)
