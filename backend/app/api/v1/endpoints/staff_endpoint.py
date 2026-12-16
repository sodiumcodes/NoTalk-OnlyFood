"""Staff endpoints for JWT login, order tracking, availability, and review management.
Domain errors map to HTTP codes in app/errors/handlers.py."""
from fastapi import BackgroundTasks, Depends, Query, Request
from sqlalchemy.orm import Session
from app.api.v1.router import staff_auth_router, staff_router as router
from app.core.rate_limit import staff_login_limiter
from app.core.security import get_staff_cafe_id
from app.database.connection import get_db
from app.schemas.order_schema import OrderResponse
from app.schemas.staff_schema import (
    ItemAvailabilityUpdate,
    MenuItemReviewUpdate,
    MenuItemStaffResponse,
    OrderStatusUpdate,
    StaffLoginRequest,
    StaffLoginResponse,
)
from app.services import embedding_sync, staff_service


@staff_auth_router.post("/login", response_model=StaffLoginResponse)
def staff_login(
    payload: StaffLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> StaffLoginResponse:
    """Authenticate a staff user and return a cafe-scoped JWT."""
    staff_login_limiter.check(request)
    return staff_service.authenticate_staff(db, payload.username, payload.password)


@router.get("/orders", response_model=list[OrderResponse])
def get_orders(
    status: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    cafe_id: str = Depends(get_staff_cafe_id),
    db: Session = Depends(get_db),
) -> list[OrderResponse]:
    """List incoming orders for the staff user's cafe, newest first."""
    return staff_service.list_orders(db, cafe_id=cafe_id, status=status, limit=limit, offset=offset)


@router.get("/orders/{order_id}", response_model=OrderResponse)
def get_single_order(
    order_id: int,
    cafe_id: str = Depends(get_staff_cafe_id),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Retrieve details for a single cafe-scoped order."""
    return staff_service.get_order(db, order_id, cafe_id=cafe_id)


@router.patch("/orders/{order_id}", response_model=OrderResponse)
def update_status(
    order_id: int,
    payload: OrderStatusUpdate,
    cafe_id: str = Depends(get_staff_cafe_id),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Update order lifecycle status within the staff user's cafe."""
    return staff_service.update_order_status(db, order_id, payload.status, cafe_id=cafe_id)


@router.get("/menu", response_model=list[MenuItemStaffResponse])
def get_menu_items(
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    cafe_id: str = Depends(get_staff_cafe_id),
    db: Session = Depends(get_db),
) -> list[MenuItemStaffResponse]:
    """List menu items for the staff user's cafe."""
    return staff_service.list_menu_items(db, cafe_id=cafe_id, limit=limit, offset=offset)


@router.get("/menu/review", response_model=list[MenuItemStaffResponse])
def get_items_for_review(
    cafe_id: str = Depends(get_staff_cafe_id),
    db: Session = Depends(get_db),
) -> list[MenuItemStaffResponse]:
    """List items with unreviewed inferred fields for the staff user's cafe."""
    return staff_service.list_review_items(db, cafe_id=cafe_id)


@router.patch("/menu/{item_id}/availability", response_model=MenuItemStaffResponse)
def toggle_availability(
    item_id: int,
    payload: ItemAvailabilityUpdate,
    background_tasks: BackgroundTasks,
    cafe_id: str = Depends(get_staff_cafe_id),
    db: Session = Depends(get_db),
) -> MenuItemStaffResponse:
    """Toggle availability; the dish is re-embedded only if its embedding is missing or outdated."""
    res = staff_service.toggle_item_availability(db, item_id, payload.is_available, cafe_id=cafe_id)
    background_tasks.add_task(embedding_sync.sync_item_embedding, item_id)
    return res


@router.patch("/menu/{item_id}", response_model=MenuItemStaffResponse)
def review_menu_item(
    item_id: int,
    payload: MenuItemReviewUpdate,
    background_tasks: BackgroundTasks,
    cafe_id: str = Depends(get_staff_cafe_id),
    db: Session = Depends(get_db),
) -> MenuItemStaffResponse:
    """Correct inferred fields and clear needs_review flag."""
    res, _ = staff_service.review_menu_item(
        db, item_id, payload.model_dump(exclude_unset=True), cafe_id=cafe_id
    )
    background_tasks.add_task(embedding_sync.sync_item_embedding, item_id)
    return res
