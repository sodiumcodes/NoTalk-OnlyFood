"""Tests for 2-minute order cancellation window, idempotency, token auth, and staff lockouts."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4
import pytest

from app.database.models import Order, OrderItem
from app.errors.order_error import OrderAllergyEditError, OrderCancelError, OrderForbiddenError
from app.errors.staff_error import InvalidStatusTransitionError
from app.services import order_service, staff_service


def _make_order(status="placed", age_seconds=30, token="valid-token-123"):
    now = datetime.now(timezone.utc)
    created = now - timedelta(seconds=age_seconds)
    item = OrderItem(
        menu_item_id=1,
        item_name="Cold Coffee",
        unit_price=Decimal("120.00"),
        quantity=1,
        line_total=Decimal("120.00"),
    )
    order = Order(
        id=77,
        order_type="dine_in",
        table_number="T-4",
        status=status,
        total_amount=Decimal("120.00"),
        access_token=token,
        created_at=created,
        items=[item],
    )
    return order, now


def test_cancel_within_window_succeeds():
    order, now = _make_order(status="placed", age_seconds=45)
    db = MagicMock()
    db.scalar.side_effect = [order, now]

    res = order_service.cancel_order(db, order_id=77, access_token="valid-token-123")
    assert res.status == "cancelled"
    assert res.cancelled_at == now
    assert len(res.items) == 1
    assert res.cancel_deadline is not None
    assert res.server_time == now
    db.commit.assert_called_once()


def test_cancel_after_window_expired_raises_409():
    order, now = _make_order(status="placed", age_seconds=130)
    db = MagicMock()
    db.scalar.side_effect = [order, now]

    with pytest.raises(OrderCancelError, match="expired"):
        order_service.cancel_order(db, order_id=77, access_token="valid-token-123")
    assert order.status == "placed"
    db.commit.assert_not_called()


def test_cancel_when_preparing_raises_409():
    order, now = _make_order(status="preparing", age_seconds=30)
    db = MagicMock()
    db.scalar.side_effect = [order, now]

    with pytest.raises(OrderCancelError, match="already being prepared"):
        order_service.cancel_order(db, order_id=77, access_token="valid-token-123")
    assert order.status == "preparing"


def test_cancel_wrong_token_forbidden():
    order, now = _make_order(status="placed", age_seconds=10)
    db = MagicMock()
    db.scalar.side_effect = [order, now]

    with pytest.raises(OrderForbiddenError):
        order_service.cancel_order(db, order_id=77, access_token="wrong-token")


def test_cancel_idempotent_when_already_cancelled():
    order, now = _make_order(status="cancelled", age_seconds=50)
    order.cancelled_at = now - timedelta(seconds=10)
    db = MagicMock()
    db.scalar.side_effect = [order, now]

    res = order_service.cancel_order(db, order_id=77, access_token="valid-token-123")
    assert res.status == "cancelled"
    db.commit.assert_not_called()


def test_staff_cannot_transition_cancelled_order():
    order, _ = _make_order(status="cancelled", age_seconds=50)
    db = MagicMock()
    db.scalar.return_value = order

    with pytest.raises(InvalidStatusTransitionError):
        staff_service.update_order_status(db, order_id=77, new_status="preparing", cafe_id="CAFE001")


def test_allergies_can_be_changed_just_after_ordering():
    order, now = _make_order(age_seconds=20)
    order.session_id = uuid4()
    session = MagicMock(preferences={"allergens": ["egg"]})
    db = MagicMock()
    db.scalar.side_effect = [order, now]
    db.get.return_value = session

    res = order_service.update_order_allergies(db, 77, "valid-token-123", ["Milk", "peanuts", "none"])
    assert res.declared_allergens == ["milk", "peanuts"]
    assert session.preferences["allergens"] == ["milk", "peanuts"]
    assert (res.allergy_edit_deadline - order.created_at).total_seconds() == 30
    db.commit.assert_called_once()


@pytest.mark.parametrize("status,age", [("placed", 40), ("preparing", 5), ("cancelled", 5)])
def test_allergies_locked_after_window_or_once_started(status, age):
    order, now = _make_order(status=status, age_seconds=age)
    db = MagicMock()
    db.scalar.side_effect = [order, now]

    with pytest.raises(OrderAllergyEditError):
        order_service.update_order_allergies(db, 77, "valid-token-123", ["milk"])
    db.commit.assert_not_called()


def test_allergy_change_needs_the_order_token():
    order, now = _make_order(age_seconds=5)
    db = MagicMock()
    db.scalar.side_effect = [order, now]

    with pytest.raises(OrderForbiddenError):
        order_service.update_order_allergies(db, 77, "wrong-token", ["milk"])
