"""Orders API endpoints for Cafe Chatbot. Domain errors map to HTTP codes in app/errors/handlers.py."""
from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session
from app.api.v1.router import order_router as router
from app.core.rate_limit import order_limiter
from app.database.connection import get_db
from app.schemas.chat_schema import AllergiesUpdate
from app.schemas.order_schema import OrderCreateRequest, OrderResponse
from app.services.order_service import cancel_order, create_order, get_order_for_customer, update_order_allergies


@router.post("", response_model=OrderResponse, status_code=201)
def place_order(
    payload: OrderCreateRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Confirm and place an order using explicit checkout and idempotency."""
    order_limiter.check(request)
    if not idempotency_key or not idempotency_key.strip():
        raise HTTPException(status_code=422, detail="Idempotency-Key header is required.")

    return create_order(
        db=db,
        session_id=payload.session_id,
        order_type=payload.order_type,
        cart_version=payload.cart_version,
        table_number=payload.table_number,
        contact=payload.contact,
        customer_name=payload.customer_name,
        device_id=payload.device_id,
        idempotency_key=idempotency_key.strip(),
    )


@router.get("/{order_id}", response_model=OrderResponse)
def get_customer_order(
    order_id: int,
    request: Request,
    order_token: str | None = Header(default=None, alias="X-Order-Token"),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Retrieve an order for the customer using per-order cryptographic token."""
    order_limiter.check(request)
    if not order_token or not order_token.strip():
        raise HTTPException(status_code=401, detail="X-Order-Token header is required.")
    return get_order_for_customer(db=db, order_id=order_id, access_token=order_token.strip())


@router.put("/{order_id}/allergies", response_model=OrderResponse)
def update_customer_order_allergies(
    order_id: int,
    payload: AllergiesUpdate,
    request: Request,
    order_token: str | None = Header(default=None, alias="X-Order-Token"),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Change the allergies on a just-placed order within the allowed window."""
    order_limiter.check(request)
    if not order_token or not order_token.strip():
        raise HTTPException(status_code=401, detail="X-Order-Token header is required.")
    return update_order_allergies(
        db=db, order_id=order_id, access_token=order_token.strip(), allergens=payload.allergens
    )


@router.post("/{order_id}/cancel", response_model=OrderResponse)
def cancel_customer_order(
    order_id: int,
    request: Request,
    order_token: str | None = Header(default=None, alias="X-Order-Token"),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Cancel an order within the allowed window using per-order cryptographic token."""
    order_limiter.check(request)
    if not order_token or not order_token.strip():
        raise HTTPException(status_code=401, detail="X-Order-Token header is required.")
    return cancel_order(db=db, order_id=order_id, access_token=order_token.strip())
