"""Tests for JWT staff authentication, cafe-scoped order management, availability, and review."""
from decimal import Decimal
from unittest.mock import MagicMock
import pytest
from fastapi import HTTPException
from app.core import security
from app.database.models import MenuItem, Order, StaffUser
from app.errors.menu_error import MenuItemNotFoundError
from app.errors.order_error import OrderNotFoundError
from app.errors.staff_error import InvalidStatusTransitionError, StaffAuthError
from app.services import staff_service


def test_jwt_auth_and_password_hashing(monkeypatch):
    monkeypatch.setattr(security.settings, "JWT_SECRET_KEY", "test-secret-key-at-least-32-chars")
    pw_hash = security.hash_password("s3cr3t")
    assert security.verify_password("s3cr3t", pw_hash) is True
    assert security.verify_password("wrong", pw_hash) is False

    token = security.create_staff_token("junipergrain.staff", "CAFE001")
    assert security.verify_staff_token(f"Bearer {token}") == "CAFE001"

    with pytest.raises(HTTPException) as exc:
        security.verify_staff_token(None)
    assert exc.value.status_code == 401

    with pytest.raises(HTTPException) as exc:
        security.verify_staff_token("Bearer invalid.token.here")
    assert exc.value.status_code == 401


def test_authenticate_staff(monkeypatch):
    monkeypatch.setattr(security.settings, "JWT_SECRET_KEY", "test-secret-key-at-least-32-chars")
    db = MagicMock()
    db.scalar.return_value = StaffUser(id=1, cafe_id="CAFE002", username="filterflame.staff", password_hash=security.hash_password("pass123"))
    res = staff_service.authenticate_staff(db, "filterflame.staff", "pass123")
    assert res.cafe_id == "CAFE002"
    assert security.verify_staff_token(f"Bearer {res.access_token}") == "CAFE002"

    with pytest.raises(StaffAuthError):
        staff_service.authenticate_staff(db, "filterflame.staff", "badpass")


def test_order_listing_and_not_found():
    db = MagicMock()
    order = Order(id=1, cafe_id="CAFE001", status="placed", order_type="dine_in", table_number="3", total_amount=Decimal("100.00"), items=[])
    db.scalars.return_value.all.return_value = [order]
    orders = staff_service.list_orders(db, cafe_id="CAFE001", status="placed")
    assert len(orders) == 1 and orders[0].order_id == 1

    db.scalar.return_value = None
    with pytest.raises(OrderNotFoundError):
        staff_service.get_order(db, 999, cafe_id="CAFE001")


def test_order_status_transitions():
    db = MagicMock()
    order = Order(id=1, cafe_id="CAFE001", status="placed", order_type="dine_in", table_number="3", total_amount=Decimal("100.00"), items=[])
    db.scalar.return_value = order
    res = staff_service.update_order_status(db, 1, "preparing", cafe_id="CAFE001")
    assert res.status == "preparing"
    with pytest.raises(InvalidStatusTransitionError):
        staff_service.update_order_status(db, 1, "placed", cafe_id="CAFE001")


def test_availability_toggle():
    db = MagicMock()
    item = MenuItem(id=1, cafe_id="CAFE001", name="Tea", price=Decimal("50.00"), diet_label="veg", is_available=True, inferred_fields=[], needs_review=False, deleted_at=None)
    db.scalar.return_value = item
    res = staff_service.toggle_item_availability(db, 1, False, cafe_id="CAFE001")
    assert res.is_available is False and item.is_available is False

    db.scalar.return_value = None
    with pytest.raises(MenuItemNotFoundError):
        staff_service.toggle_item_availability(db, 999, True, cafe_id="CAFE001")


def test_menu_review_and_content_hash():
    db = MagicMock()
    item = MenuItem(
        id=2, cafe_id="CAFE001", name="Pasta", description="Creamy pasta", price=Decimal("220.00"), category="Mains",
        diet_label="veg", diet_reason="Creamy pasta", allergens=["dairy"], is_available=True,
        inferred_fields=["diet_label"], needs_review=True, content_hash="old-hash", deleted_at=None,
    )
    db.scalar.return_value = item
    db.scalars.return_value.all.return_value = [item]
    assert len(staff_service.list_review_items(db, cafe_id="CAFE001")) == 1
    res, hash_changed = staff_service.review_menu_item(db, 2, {"diet_label": "veg", "allergens": ["dairy", "gluten"], "needs_review": False}, cafe_id="CAFE001")
    assert res.needs_review is False and "diet_label" not in res.inferred_fields and hash_changed is True


def _review_item(**overrides):
    fields = dict(
        id=3, cafe_id="CAFE001", name="Margherita Pizza", description="Tomato, mozzarella and basil", price=Decimal("269.00"),
        category="Pizza", diet_label="veg", diet_reason="Mozzarella pizza", allergens=["gluten", "milk"], is_available=True,
        inferred_fields=["diet_label", "allergens"], needs_review=True, content_hash="h", deleted_at=None,
    )
    fields.update(overrides)
    return MenuItem(**fields)


def test_confirming_review_clears_all_inferred_fields():
    db = MagicMock()
    item = _review_item()
    db.scalar.return_value = item
    res, _ = staff_service.review_menu_item(db, 3, {"needs_review": False}, cafe_id="CAFE001")
    assert res.needs_review is False and res.inferred_fields == []
    # "Looks right" changes no values.
    assert item.diet_label == "veg" and item.diet_reason == "Mozzarella pizza" and item.allergens == ["gluten", "milk"]


def test_edit_kept_under_review_only_clears_edited_field():
    db = MagicMock()
    db.scalar.return_value = _review_item()
    res, _ = staff_service.review_menu_item(db, 3, {"diet_label": "egg", "needs_review": True}, cafe_id="CAFE001")
    assert res.needs_review is True and res.inferred_fields == ["allergens"]


def test_diet_reason_and_category_can_be_cleared():
    db = MagicMock()
    item = _review_item()
    db.scalar.return_value = item
    staff_service.review_menu_item(db, 3, {"diet_reason": None, "category": "   ", "needs_review": False}, cafe_id="CAFE001")
    assert item.diet_reason is None and item.category is None

    # A null diet_label is ignored (the column is required); fields that weren't sent stay as they were.
    item = _review_item()
    db.scalar.return_value = item
    staff_service.review_menu_item(db, 3, {"diet_label": None, "needs_review": False}, cafe_id="CAFE001")
    assert item.diet_label == "veg" and item.category == "Pizza" and item.diet_reason == "Mozzarella pizza"


@pytest.mark.parametrize(
    "bad_secret",
    [None, "", "short-secret", "dev-staff-jwt-secret-change-in-prod"],
)
def test_jwt_rejects_missing_default_or_short_secret(monkeypatch, bad_secret):
    monkeypatch.setattr(security.settings, "JWT_SECRET_KEY", "valid-secret-key-at-least-32-chars")
    token = security.create_staff_token("junipergrain.staff", "CAFE001")

    monkeypatch.setattr(security.settings, "JWT_SECRET_KEY", bad_secret)
    with pytest.raises(RuntimeError, match="at least 32 characters"):
        security.create_staff_token("junipergrain.staff", "CAFE001")
    with pytest.raises(HTTPException) as exc_info:
        security.verify_staff_token(f"Bearer {token}")
    assert exc_info.value.status_code == 401


def test_staff_order_shows_declared_and_dish_allergens():
    from app.database.models import OrderItem

    db = MagicMock()
    paneer = MenuItem(id=7, cafe_id="CAFE001", name="Paneer Tikka", allergens=["milk"])
    fries = MenuItem(id=8, cafe_id="CAFE001", name="Fries", allergens=None)
    order = Order(
        id=5, cafe_id="CAFE001", status="placed", order_type="dine_in", table_number="4", total_amount=Decimal("300.00"),
        access_token="customer-secret", declared_allergens=["milk", "peanuts"],
        items=[
            OrderItem(menu_item_id=7, item_name="Paneer Tikka", unit_price=Decimal("200.00"), quantity=1, line_total=Decimal("200.00"), menu_item=paneer),
            OrderItem(menu_item_id=8, item_name="Fries", unit_price=Decimal("100.00"), quantity=1, line_total=Decimal("100.00"), menu_item=fries),
        ],
    )
    db.scalar.return_value = order
    res = staff_service.get_order(db, 5, cafe_id="CAFE001")
    assert res.declared_allergens == ["milk", "peanuts"]
    assert [i.allergens for i in res.items] == [["milk"], None]
    assert res.access_token is None  # staff never get the customer's order token

    order.declared_allergens = None
    assert staff_service.get_order(db, 5, cafe_id="CAFE001").declared_allergens == []


def test_staff_scope_comes_from_database(monkeypatch):
    monkeypatch.setattr(security.settings, "JWT_SECRET_KEY", "test-secret-key-at-least-32-chars")
    token = security.create_staff_token("filterflame.staff", "CAFE002")
    db = MagicMock()

    db.scalar.return_value = StaffUser(id=2, cafe_id="CAFE002", username="filterflame.staff", password_hash="x")
    assert security.get_staff_cafe_id(f"Bearer {token}", db) == "CAFE002"

    # Account deleted after the token was issued.
    db.scalar.return_value = None
    with pytest.raises(HTTPException) as exc:
        security.get_staff_cafe_id(f"Bearer {token}", db)
    assert exc.value.status_code == 401

    # Account moved to another cafe: the old token no longer grants access.
    db.scalar.return_value = StaffUser(id=2, cafe_id="CAFE001", username="filterflame.staff", password_hash="x")
    with pytest.raises(HTTPException) as exc:
        security.get_staff_cafe_id(f"Bearer {token}", db)
    assert exc.value.status_code == 401


def test_cafe2_staff_cannot_reach_cafe1_order_or_menu_item(monkeypatch):
    """Every staff query is filtered by the caller's cafe, so another cafe's rows come back as 404."""
    from fastapi.testclient import TestClient
    from app.database.connection import get_db
    from app.main import app

    monkeypatch.setattr(security.settings, "JWT_SECRET_KEY", "test-secret-key-at-least-32-chars")
    token = security.create_staff_token("filterflame.staff", "CAFE002")
    staff = StaffUser(id=2, cafe_id="CAFE002", username="filterflame.staff", password_hash="x")
    statements = []

    def scalar(stmt):
        statements.append(stmt)
        # The staff lookup succeeds; any cafe-scoped row lookup finds nothing for CAFE002.
        return staff if stmt.column_descriptions[0]["entity"] is StaffUser else None

    db = MagicMock()
    db.scalar.side_effect = scalar
    app.dependency_overrides[get_db] = lambda: db
    try:
        client = TestClient(app)
        headers = {"Authorization": f"Bearer {token}"}
        assert client.get("/api/v1/staff/orders/1", headers=headers).status_code == 404
        assert client.patch("/api/v1/staff/orders/1", json={"status": "preparing"}, headers=headers).status_code == 404
        assert client.patch("/api/v1/staff/menu/1/availability", json={"is_available": False}, headers=headers).status_code == 404
        assert client.patch("/api/v1/staff/menu/1", json={"needs_review": False}, headers=headers).status_code == 404
    finally:
        app.dependency_overrides.pop(get_db, None)

    row_lookups = [s for s in statements if s.column_descriptions[0]["entity"] is not StaffUser]
    assert len(row_lookups) == 4
    for stmt in row_lookups:
        params = stmt.compile().params.values()
        assert "CAFE002" in params and "CAFE001" not in params


def test_staff_login_is_rate_limited(monkeypatch):
    from fastapi.testclient import TestClient
    from app.api.v1.endpoints import staff_endpoint
    from app.core.rate_limit import RateLimiter
    from app.main import app

    limiter = RateLimiter("2/minute")
    monkeypatch.setattr(staff_endpoint, "staff_login_limiter", limiter)
    monkeypatch.setattr(
        staff_endpoint.staff_service,
        "authenticate_staff",
        lambda db, u, p: (_ for _ in ()).throw(staff_endpoint.staff_service.StaffAuthError("Invalid credentials")),
    )

    client = TestClient(app)
    for _ in range(2):
        res = client.post("/api/v1/staff/login", json={"username": "u", "password": "p"})
        assert res.status_code == 401

    res_limited = client.post("/api/v1/staff/login", json={"username": "u", "password": "p"})
    assert res_limited.status_code == 429
    assert "Retry-After" in res_limited.headers


def test_seed_usernames_come_from_cafe_names():
    from scripts.seed_staff import generate_password, staff_username

    assert staff_username("Juniper & Grain Cafe") == "junipergrain.staff"
    assert staff_username("The Tandoor Table") == "tandoortable.staff"
    pw = generate_password()
    assert len(pw) >= 14 and any(c.isdigit() for c in pw) and pw != generate_password()


def test_login_without_jwt_secret_is_503_not_500(monkeypatch):
    from app.errors.staff_error import StaffLoginDisabledError

    monkeypatch.setattr(staff_service.settings, "JWT_SECRET_KEY", "")
    db = MagicMock()
    with pytest.raises(StaffLoginDisabledError):
        staff_service.authenticate_staff(db, "filterflame.staff", "whatever")
    db.scalar.assert_not_called()
