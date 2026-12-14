"""
Session API endpoints for Cafe Chatbot.
Responsibilities:
    - Create customer sessions.
    - Retrieve session status.
    - Retrieve persisted conversation history.
"""

from uuid import UUID
from fastapi import Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session
from app.api.v1.router import session_router as router
from app.core.rate_limit import cart_ip_limiter, cart_limiter, session_limiter
from app.database.connection import get_db
from app.errors.session_error import SessionClosedError, SessionCompletedError, SessionExpiredError
from app.schemas.chat_schema import (
    AllergiesUpdate,
    ChatHistoryResponse,
    ChatMessageResponse,
    ChatSuggestion,
    SavedPreferences,
)
from app.schemas.session_schema import SessionCreateRequest, SessionCreateResponse, SessionStatusResponse
from app.services.chat_service import get_chat_history
from app.services.session_service import (
    close_chat_session,
    load_preferences,
    create_chat_session,
    get_chat_session,
    save_allergies,
    validate_session_active,
)
from app.services.specials_service import todays_specials


@router.post(
    "",
    response_model=SessionCreateResponse,
    status_code=201,
)
def create_session(
    request: Request,
    payload: SessionCreateRequest,
    db: Session = Depends(get_db),
) -> SessionCreateResponse:
    """Create a new customer chat session scoped to a valid cafe."""
    session_limiter.check(request)
    chat_session = create_chat_session(db, cafe_id=payload.cafe_id)

    return SessionCreateResponse(
        session_id=chat_session.id,
        cafe_id=chat_session.cafe_id,
    )


@router.get(
    "/{session_id}",
    response_model=SessionStatusResponse,
)
def get_session(
    session_id: UUID,
    db: Session = Depends(get_db),
) -> SessionStatusResponse:
    """Retrieve the current status of a customer session."""

    try:
        chat_session = validate_session_active(db=db, session_id=session_id, slide_activity=False)
        return SessionStatusResponse(
            session_id=chat_session.id,
            cafe_id=chat_session.cafe_id,
            status=chat_session.status,
            preferences=SavedPreferences.from_state(load_preferences(chat_session)),
        )
    except SessionExpiredError:
        return SessionStatusResponse(
            session_id=session_id,
            status="expired",
        )
    except SessionCompletedError:
        return SessionStatusResponse(
            session_id=session_id,
            status="completed",
        )
    except SessionClosedError:
        return SessionStatusResponse(
            session_id=session_id,
            status="closed",
        )


@router.get(
    "/{session_id}/specials",
    response_model=list[ChatSuggestion],
)
def get_specials(
    session_id: UUID,
    db: Session = Depends(get_db),
) -> list[ChatSuggestion]:
    """Today's specials of the session's cafe, within the customer's saved diet and allergies."""
    chat_session = validate_session_active(db=db, session_id=session_id, slide_activity=False)
    saved = load_preferences(chat_session)
    items = todays_specials(
        db, chat_session.cafe_id, saved.get("dietary_preference", "no_preference"), saved.get("allergens")
    )
    return [ChatSuggestion.from_item(item) for item in items]


@router.put(
    "/{session_id}/allergies",
    response_model=SavedPreferences,
)
def update_allergies(
    session_id: UUID,
    payload: AllergiesUpdate,
    request: Request,
    db: Session = Depends(get_db),
) -> SavedPreferences:
    """Save the allergies chosen at checkout. The chat uses the same list."""
    # Part of checking out, so it shares the cart's limits.
    cart_limiter.check(request, key=f"session:{session_id}")
    cart_ip_limiter.check(request)
    return SavedPreferences.from_state(save_allergies(db, session_id, payload.allergens))


@router.post(
    "/{session_id}/close",
    response_model=SessionStatusResponse,
)
def close_session(
    session_id: UUID,
    db: Session = Depends(get_db),
) -> SessionStatusResponse:
    """Idempotently close an active customer session."""
    chat_session = close_chat_session(db=db, session_id=session_id)
    return SessionStatusResponse(
        session_id=chat_session.id,
        status=chat_session.status,
    )


@router.get(
    "/{session_id}/messages",
    response_model=ChatHistoryResponse,
)
def get_session_messages(
    session_id: UUID,
    limit: int = Query(
        default=50,
        ge=1,
        le=100,
    ),
    db: Session = Depends(get_db),
) -> ChatHistoryResponse:
    """
    Retrieve the most recent messages for a session.

    Messages are returned in chronological order.
    """

    # Validate the session before retrieving its messages.
    chat_session = get_chat_session(
        db=db,
        session_id=session_id,
    )

    if chat_session is None:
        raise HTTPException(
            status_code=404,
            detail="Chat session not found.",
        )

    messages = get_chat_history(
        db=db,
        session_id=session_id,
        limit=limit,
    )

    return ChatHistoryResponse(
        session_id=session_id,
        messages=[
            ChatMessageResponse.model_validate(message)
            for message in messages
        ],
    )
