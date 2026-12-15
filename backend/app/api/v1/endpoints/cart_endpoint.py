"""Cart API endpoints for Cafe Chatbot. Domain errors map to HTTP codes in app/errors/handlers.py."""
from uuid import UUID
from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session
from app.api.v1.router import cart_router as router
from app.core.rate_limit import cart_ip_limiter, cart_limiter
from app.database.connection import get_db
from app.schemas.cart_schema import (
    CartItemAdd,
    CartItemUpdate,
    CartResponse,
)
from app.services import cart_service


def _check_cart_limits(request: Request, session_id: UUID) -> None:
    """Enforce per-session and higher per-IP rate limits for cart routes."""
    cart_limiter.check(request, key=f"session:{session_id}")
    cart_ip_limiter.check(request)


@router.get("/{session_id}", response_model=CartResponse)
def get_cart(session_id: UUID, request: Request, db: Session = Depends(get_db)) -> CartResponse:
    """Retrieve current session cart with calculated prices and version."""
    _check_cart_limits(request, session_id)
    return cart_service.get_cart(db, session_id)


@router.post("/{session_id}/items", response_model=CartResponse, status_code=200)
def add_item(session_id: UUID, payload: CartItemAdd, request: Request, db: Session = Depends(get_db)) -> CartResponse:
    """Add an item or increment quantity in the cart."""
    _check_cart_limits(request, session_id)
    return cart_service.add_item(
        db, session_id, payload.item_id, payload.quantity,
        payload.special_request, payload.expected_version
    )


@router.patch("/{session_id}", response_model=CartResponse)
def update_item(session_id: UUID, payload: CartItemUpdate, request: Request, db: Session = Depends(get_db)) -> CartResponse:
    """Update item quantity or special request directly without LLM."""
    _check_cart_limits(request, session_id)
    return cart_service.update_item(
        db, session_id, payload.item_id, payload.quantity,
        payload.special_request, payload.expected_version
    )


@router.delete("/{session_id}/items/{item_id}", response_model=CartResponse)
def remove_item(session_id: UUID, item_id: int, request: Request, expected_version: int = Query(ge=1), db: Session = Depends(get_db)) -> CartResponse:
    """Remove a specific item line from the cart."""
    _check_cart_limits(request, session_id)
    return cart_service.remove_item(db, session_id, item_id, expected_version)
