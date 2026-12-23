"""Order service managing checkout, DB price revalidation, cancellation, and idempotency."""
import hashlib, json, secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.dietary import canonical_allergens
from app.database.models import Cafe, Cart, ChatSession, MenuItem, Order, OrderIdempotency, OrderItem
from app.errors.cart_error import StaleCartError
from app.errors.order_error import (
    EmptyCartError,
    IdempotencyConflictError,
    ItemUnavailableError,
    OrderAllergyEditError,
    OrderCancelError,
    OrderForbiddenError,
    OrderNotFoundError,
    TableInUseError,
)
from app.errors.session_error import SessionNotFoundError
from app.schemas.order_schema import OrderItemResponse, OrderResponse
from app.services import cart_service, session_service


def _get_db_now(db: Session) -> datetime:
    """Current time from PostgreSQL, so time-window checks don't depend on the app server clock."""
    return db.scalar(select(func.now()))


def _hash_request(data: dict) -> str:
    # Produce consistent SHA256 digest of normalized request fields
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()

def _format_order(order: Order, server_time: datetime | None = None) -> OrderResponse:
    # Snapshot past items and line amounts accurately
    items = [OrderItemResponse(
        menu_item_id=i.menu_item_id, 
        item_name=i.item_name, 
        unit_price=i.unit_price,
        quantity=i.quantity, 
        line_total=i.line_total, 
        special_request=i.special_request

    ) for i in order.items]

    created_at = order.created_at
    cancel_deadline = (
        created_at + timedelta(seconds=settings.ORDER_CANCEL_WINDOW_SECONDS) if created_at else None
    )

    allergy_edit_deadline = (
        created_at + timedelta(seconds=settings.ORDER_ALLERGY_EDIT_WINDOW_SECONDS) if created_at else None
    )

    return OrderResponse(
        order_id=order.id, 
        status=order.status, 
        order_type=order.order_type,
        table_number=order.table_number, 
        customer_name=order.customer_name,
        contact=order.contact, 
        total=order.total_amount, 
        items=items,
        access_token=order.access_token or None,
        created_at=created_at,
        cancelled_at=order.cancelled_at,
        cancel_deadline=cancel_deadline,
        allergy_edit_deadline=allergy_edit_deadline,
        server_time=server_time or datetime.now(timezone.utc),
        declared_allergens=list(order.declared_allergens or []),
    )


def _declared_allergens(chat_session: ChatSession) -> list[str]:
    """Allergies the customer declared this visit ([] when they said none or weren't asked)."""
    prefs = chat_session.preferences if isinstance(chat_session.preferences, dict) else {}
    allergens = prefs.get("allergens") or []
    if not isinstance(allergens, list):
        return []
    return sorted({str(a).strip().lower() for a in allergens if str(a).strip() and str(a).strip().lower() != "none"})


def _lock_session(db: Session, session_id: UUID) -> ChatSession | None:
    # Row lock held until commit/rollback, so confirms for one session run one at a time.
    stmt = (
        select(ChatSession)
        .where(ChatSession.id == session_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return db.execute(stmt).scalar_one_or_none()


def _replay_order(db: Session, session_id: UUID, idempotency_key: str, req_hash: str) -> OrderResponse | None:
    """Return the order already placed under this key, or None if the key is unused."""
    record = db.scalar(select(OrderIdempotency).where(
        OrderIdempotency.session_id == session_id,
        OrderIdempotency.idempotency_key == idempotency_key
    ))
    if not record:
        return None
    if record.request_hash != req_hash:
        raise IdempotencyConflictError("Idempotency key reused with different request payload.")
    return _format_order(record.order)


OPEN_ORDER_STATUSES = ("placed", "preparing", "ready")


def _check_table_free(db: Session, cafe_id: str, table_number: str, session_id: UUID,
                      device_id: UUID | None) -> None:
    """Refuse a table another customer holds: they have an open dine-in order there from the last
    TABLE_HOLD_HOURS. The same session or the same browser (device_id) may reuse its own table."""
    # Serialise claims of one table so two customers can't take it at the same moment.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"table:{cafe_id}:{table_number}"})
    db_now = _get_db_now(db)
    # IS NOT DISTINCT FROM keeps orders whose session was removed (NULL) counted as "someone else"
    same_customer = Order.session_id.is_not_distinct_from(session_id)
    if device_id is not None:
        same_customer = or_(same_customer, Order.device_id.is_not_distinct_from(device_id))
    held_by_other = db.scalar(
        select(Order.id).where(
            Order.cafe_id == cafe_id,
            Order.order_type == "dine_in",
            Order.table_number == table_number,
            Order.status.in_(OPEN_ORDER_STATUSES),
            Order.created_at > db_now - timedelta(hours=settings.TABLE_HOLD_HOURS),
            ~same_customer,
        ).limit(1)
    )
    if held_by_other is not None:
        raise TableInUseError(int(table_number))


def create_order(db: Session, session_id: UUID, order_type: str, cart_version: int,
                 table_number: int | None, contact: str | None, idempotency_key: str,
                 customer_name: str | None = None, device_id: UUID | None = None) -> OrderResponse:
    """Place an order from the session's cart in a single locked transaction."""
    table = str(table_number) if table_number is not None else None
    hashed = {
        "session_id": str(session_id),
        "order_type": order_type,
        "table": table,
        "contact": contact,
    }
    if customer_name is not None:
        hashed["customer_name"] = customer_name
    req_hash = _hash_request(hashed)

    try:
        return _create_order_locked(
            db, session_id, order_type, cart_version, table, contact, idempotency_key, req_hash,
            customer_name, device_id,
        )
    except IntegrityError:
        # The unique key is the last line of defence: hand back the winner's order.
        db.rollback()
        replay = _replay_order(db, session_id, idempotency_key, req_hash)
        if replay is None:
            raise
        return replay
    except Exception:
        # Release row locks as soon as a confirm is rejected.
        db.rollback()
        raise


def _create_order_locked(db: Session, session_id: UUID, order_type: str, cart_version: int,
                         table_number: str | None, contact: str | None, idempotency_key: str,
                         req_hash: str, customer_name: str | None = None,
                         device_id: UUID | None = None) -> OrderResponse:
    # Nothing here may commit before the final commit, or the locks are released early.

    # 1. Lock the session and validate it exists
    chat_session = _lock_session(db, session_id)
    if not chat_session:
        raise SessionNotFoundError(f"Session {session_id} not found.")

    # 2. Check idempotency record (must allow retries even if session completed)
    replay = _replay_order(db, session_id, idempotency_key, req_hash)
    if replay is not None:
        return replay

    # 3. Check session lifecycle status (completed, closed, expired)
    session_service.validate_session_active(db, session_id, slide_activity=False)

    # 4. Validate cart lines and concurrency version
    cart = db.get(Cart, session_id, with_for_update=True, populate_existing=True)
    lines_data = cart.state.get("lines", []) if cart else []

    if not lines_data: 
        raise EmptyCartError("Cannot place order with an empty cart.")

    if not cart or cart.version != cart_version:
        raise StaleCartError(cart_service.cart_snapshot(db, session_id))

    # 5. Re-check item availability and recalculate totals strictly from DB
    item_ids = [l["item_id"] for l in lines_data]
    menu_items = {
            m.id: m 
            for m in db.scalars(select(MenuItem)
            .where(MenuItem.id.in_(item_ids))).all()
        }
    current_cart = cart_service.build_cart_response(
        session_id, cart.version, lines_data, db, cafe_id=chat_session.cafe_id
    )
    if current_cart.unavailable_lines:
        raise ItemUnavailableError(current_cart)

    # 5b. A dine-in table can't be taken while another customer's order there is open
    if order_type == "dine_in" and table_number is not None:
        _check_table_free(db, chat_session.cafe_id, table_number, session_id, device_id)

    order_items_to_create, total_amount = [], Decimal("0.00")

    for l in lines_data:
        m = menu_items[l["item_id"]]
        unit_price = Decimal(str(m.price))
        line_tot = unit_price * l["quantity"]
        total_amount += line_tot
        order_items_to_create.append(OrderItem(
            menu_item_id=m.id, 
            item_name=m.name, 
            unit_price=unit_price,
            quantity=l["quantity"], 
            special_request=l.get("special_request"), 
            line_total=line_tot
        ))

    # 6. Atomically persist order, items, idempotency key, complete session, and clear cart
    cafe = db.get(Cafe, chat_session.cafe_id)
    access_token = secrets.token_urlsafe(32)
    order = Order(
        session_id=session_id,
        cafe_id=chat_session.cafe_id,
        cafe_name=cafe.name if cafe else None,
        order_type=order_type, 
        table_number=table_number,
        contact=contact, 
        customer_name=customer_name,
        device_id=device_id,
        status="placed", 
        total_amount=total_amount, 
        items=order_items_to_create,
        access_token=access_token,
        declared_allergens=_declared_allergens(chat_session),
    )
    db.add(order)
    db.flush()
    db.add(OrderIdempotency(session_id=session_id, 
                            idempotency_key=idempotency_key, 
                            request_hash=req_hash, 
                            order_id=order.id)
                        )
    cart.state, cart.version = {"lines": []}, cart.version + 1

    # Mark the session completed in the same transaction
    chat_session.status = "completed"

    db.commit()
    db.refresh(order)
    return _format_order(order, server_time=_get_db_now(db))


def _verify_order_access(order: Order | None, order_id: int, access_token: str) -> Order:
    if not order:
        raise OrderNotFoundError(f"Order #{order_id} not found.")
    if not access_token or not order.access_token or not secrets.compare_digest(order.access_token, access_token):
        raise OrderForbiddenError("Invalid or missing order access token.")
    return order


def get_order_for_customer(db: Session, order_id: int, access_token: str) -> OrderResponse:
    """Retrieve a single order for the customer using its per-order access token."""
    order = _verify_order_access(db.get(Order, order_id), order_id, access_token)
    return _format_order(order, server_time=_get_db_now(db))


# A save sent in the last second still counts after the network delay.
ALLERGY_EDIT_GRACE_SECONDS = 2


def update_order_allergies(db: Session, order_id: int, access_token: str, allergens: list[str]) -> OrderResponse:
    """Replace the allergies on a just-placed order, so staff see the change.

    Allowed within ORDER_ALLERGY_EDIT_WINDOW_SECONDS of placement while still 'placed'.
    """
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    order = _verify_order_access(order, order_id, access_token)
    db_now = _get_db_now(db)

    window = timedelta(seconds=settings.ORDER_ALLERGY_EDIT_WINDOW_SECONDS + ALLERGY_EDIT_GRACE_SECONDS)
    if order.status != "placed" or (db_now - order.created_at) > window:
        raise OrderAllergyEditError(
            "The kitchen already has your order. Please tell our staff about any allergy changes."
        )

    order.declared_allergens = sorted(canonical_allergens(allergens) - {"none"})
    # Keep the visit's saved answer in line with the order.
    chat_session = db.get(ChatSession, order.session_id) if order.session_id else None
    if chat_session is not None:
        chat_session.preferences = {
            **session_service.load_preferences(chat_session),
            "allergens": order.declared_allergens,
            "allergens_asked": True,
        }
    db.commit()
    db.refresh(order)
    return _format_order(order, server_time=db_now)


def cancel_order(db: Session, order_id: int, access_token: str) -> OrderResponse:
    """Cancel an order within ORDER_CANCEL_WINDOW_SECONDS if still in 'placed' status."""
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    order = _verify_order_access(order, order_id, access_token)

    db_now = _get_db_now(db)

    # Idempotent: already cancelled returns current order without error
    if order.status == "cancelled":
        return _format_order(order, server_time=db_now)

    if order.status != "placed":
        raise OrderCancelError("Order is already being prepared and can no longer be cancelled.")

    if (db_now - order.created_at) > timedelta(seconds=settings.ORDER_CANCEL_WINDOW_SECONDS):
        raise OrderCancelError("Cancellation window has expired.")

    order.status = "cancelled"
    order.cancelled_at = db_now
    db.commit()
    db.refresh(order)
    return _format_order(order, server_time=db_now)
