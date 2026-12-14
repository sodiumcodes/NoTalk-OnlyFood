"""Session cart with optimistic versioning. Prices always come from the menu table, never the client."""
import copy
from decimal import Decimal
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified
from app.core.config import settings
from app.database.models import Cart, MenuItem
from app.errors.cart_error import CartValidationError, StaleCartError
from app.errors.menu_error import MenuItemNotFoundError
from app.services.session_service import validate_session_active
from app.schemas.cart_schema import CartLineResponse, CartResponse, UnavailableCartLine


def build_cart_response(session_id: UUID, version: int, lines_data: list[dict], db: Session,
                        cafe_id: str | None = None) -> CartResponse:
    """Build the cart response using current menu item details and DB prices."""
    if not lines_data:
        return CartResponse(session_id=session_id, version=version, lines=[], total=Decimal("0.00"))

    # Fetch all menu items in one query to avoid individual DB queries per item.
    item_ids = [l["item_id"] for l in lines_data]
    items = {m.id: m for m in db.scalars(select(MenuItem).where(MenuItem.id.in_(item_ids))).all()}

    lines, unavailable, total = [], [], Decimal("0.00")
    for l in lines_data:
        item = items.get(l["item_id"])

        # Listed apart and left out of the total, so the customer can see and remove them.
        other_cafe = bool(item and cafe_id and item.cafe_id != cafe_id)
        if not item or other_cafe or item.deleted_at or not item.is_available:
            # Never reveal another cafe's dish name.
            name = item.name if item and not other_cafe else "An item no longer on the menu"
            unavailable.append(UnavailableCartLine(item_id=l["item_id"], name=name))
            continue

        line_tot = Decimal(str(item.price)) * l["quantity"]
        total += line_tot
        lines.append(
            CartLineResponse(
                item_id=item.id,
                name=item.name,
                quantity=l["quantity"],
                unit_price=Decimal(str(item.price)),
                line_total=line_tot,
                special_request=l.get("special_request"),
                allergens=item.allergens or [],
            )
        )

    return CartResponse(
        session_id=session_id, version=version, lines=lines, total=total, unavailable_lines=unavailable
    )


def cart_snapshot(db: Session, session_id: UUID, cafe_id: str | None = None) -> CartResponse:
    """Current cart priced from the DB, without writing. Callers must have validated the session."""
    cart = db.get(Cart, session_id)
    if cart is None:
        # No cart row yet; the first change creates it at version 1.
        return build_cart_response(session_id, 1, [], db)
    return build_cart_response(session_id, cart.version, cart.state.get("lines", []), db, cafe_id=cafe_id)


def _create_cart_if_missing(db: Session, session_id: UUID) -> None:
    """Insert an empty cart unless the session already has one."""
    # ON CONFLICT lets parallel first requests share one row instead of colliding.
    db.execute(
        insert(Cart)
        .values(session_id=session_id, state={"lines": []}, version=1)
        .on_conflict_do_nothing(index_elements=[Cart.session_id])
    )


def get_cart(db: Session, session_id: UUID) -> CartResponse:
    """Validate the session and return its cart."""
    chat_session = validate_session_active(db, session_id, slide_activity=True)
    return cart_snapshot(db, session_id, cafe_id=chat_session.cafe_id)


def add_item(
    db: Session,
    session_id: UUID,
    item_id: int,
    quantity: int,
    special_request: str | None,
    expected_version: int
) -> CartResponse:
    """Add an item to the cart or increase its existing quantity."""
    chat_session = validate_session_active(db, session_id, slide_activity=True)

    item = db.get(MenuItem, item_id)
    if not item or item.deleted_at:
        raise MenuItemNotFoundError(f"Menu item {item_id} not found.")

    # Reject items that belong to a different cafe than the session.
    if item.cafe_id != chat_session.cafe_id:
        raise CartValidationError(f"Menu item '{item.name}' does not belong to this cafe.")

    if not item.is_available:
        raise CartValidationError(f"Menu item '{item.name}' is currently unavailable.")

    if quantity < 1 or quantity > settings.CART_MAX_QUANTITY:
        raise CartValidationError(f"Quantity must be between 1 and {settings.CART_MAX_QUANTITY}.")

    def mutate(lines: list[dict]) -> list[dict]:
        for l in lines:
            if l["item_id"] == item_id:
                if l["quantity"] + quantity > settings.CART_MAX_QUANTITY:
                    raise CartValidationError(f"Total exceeds limit {settings.CART_MAX_QUANTITY}.")
                l["quantity"] += quantity
                # Only overwrite the special request when a new one is given.
                if special_request is not None:
                    l["special_request"] = special_request
                return lines

        lines.append({"item_id": item_id, "quantity": quantity, "special_request": special_request})
        return lines

    return _mutate_cart(db, session_id, expected_version, mutate, cafe_id=chat_session.cafe_id)


def update_item(
    db: Session,
    session_id: UUID,
    item_id: int,
    quantity: int | None,
    special_request: str | None,
    expected_version: int
) -> CartResponse:
    """Update an existing item's quantity or special request. Quantity 0 removes the line."""
    chat_session = validate_session_active(db, session_id, slide_activity=True)

    if quantity is not None and quantity > settings.CART_MAX_QUANTITY:
        raise CartValidationError(f"Quantity cannot exceed {settings.CART_MAX_QUANTITY}.")

    def mutate(lines: list[dict]) -> list[dict]:
        target = next((l for l in lines if l["item_id"] == item_id), None)
        if not target:
            raise CartValidationError(f"Item {item_id} not in cart.")

        if quantity == 0:
            return [l for l in lines if l["item_id"] != item_id]
        if quantity is not None:
            target["quantity"] = quantity
        # An empty string clears the request; None leaves it unchanged.
        if special_request is not None:
            target["special_request"] = special_request or None
        return lines

    return _mutate_cart(db, session_id, expected_version, mutate, cafe_id=chat_session.cafe_id)


def remove_item(db: Session, session_id: UUID, item_id: int, expected_version: int) -> CartResponse:
    """Remove an item by reusing the update operation with quantity zero."""
    return update_item(db, session_id, item_id, quantity=0, special_request=None, expected_version=expected_version)


def _mutate_cart(db: Session, session_id: UUID, expected_version: int, mutate_fn,
                 cafe_id: str | None = None) -> CartResponse:
    """Apply a cart change only if the client's version matches. Callers validate the session."""
    try:
        _create_cart_if_missing(db, session_id)

        # Lock the row so the version check and the write cannot be interleaved.
        # populate_existing discards any copy read before the lock was held.
        cart = db.get(Cart, session_id, with_for_update=True, populate_existing=True)

        if cart.version != expected_version:
            # Return the latest cart so the client can resolve the conflict.
            raise StaleCartError(
                build_cart_response(session_id, cart.version, cart.state.get("lines", []), db, cafe_id=cafe_id)
            )

        # Deepcopy so the mutation does not change the loaded JSONB in place before the dirty check.
        new_lines = mutate_fn(copy.deepcopy(cart.state.get("lines", [])))

        cart.state = {"lines": new_lines}
        flag_modified(cart, "state")
        # Kept locally: re-reading after commit could pick up a later request's version.
        new_version = cart.version + 1
        cart.version = new_version
        db.commit()
    except Exception:
        # Release the row lock straight away.
        db.rollback()
        raise

    return build_cart_response(session_id, new_version, new_lines, db, cafe_id=cafe_id)
