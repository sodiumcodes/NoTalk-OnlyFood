"""
Session service for Cafe Chatbot.

Responsibilities:
    - Create new chat sessions.
    - Retrieve existing chat sessions.
    - Validate session status and idle expiry.
    - Save and load diet and allergy preferences.
    - Close sessions.
"""
import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID
from sqlalchemy import select, update
from sqlalchemy.orm import Session as DBSession
from app.core.config import settings
from app.core.dietary import canonical_allergens, normalize_dietary_preference
from app.database.models.cafe import Cafe
from app.database.models.session import ChatSession
from app.errors.session_error import (
    InvalidCafeError,
    SessionClosedError,
    SessionCompletedError,
    SessionExpiredError,
    SessionNotFoundError,
)

logger = logging.getLogger(__name__)

# Conversation state that must outlive the in-memory checkpointer.
PREFERENCE_KEYS = (
    "dietary_preference",
    "allergens",
    "dietary_asked",
    "allergens_asked",
)

def create_chat_session(db: DBSession, cafe_id: str) -> ChatSession:
    """Create and persist a new customer chat session scoped to one cafe."""
    normalized_cafe_id = cafe_id.strip()
    cafe = db.get(Cafe, normalized_cafe_id)
    if cafe is None:
        raise InvalidCafeError(f"Cafe '{normalized_cafe_id}' not found.")

    chat_session = ChatSession(cafe_id=cafe.cafe_id)
    try:
        db.add(chat_session)
        db.commit()
        db.refresh(chat_session)
        logger.info("Created chat session %s", chat_session.id)
        return chat_session
    except Exception:
        db.rollback()
        logger.exception("Failed to create chat session")
        raise


def get_chat_session(db: DBSession, session_id: UUID) -> ChatSession | None:
    """Retrieve a chat session by UUID, or None if it does not exist."""
    return db.execute(select(ChatSession).where(ChatSession.id == session_id)).scalar_one_or_none()


def validate_session_active(
    db: DBSession,
    session_id: UUID,
    slide_activity: bool = True,
) -> ChatSession:
    """
    Validate that a session exists, is active, and has not exceeded idle TTL.
    If expired, transitions status to 'expired'.
    If active and slide_activity=True, slides last_active forward to now.
    """
    chat_session = get_chat_session(db=db, session_id=session_id)
    if chat_session is None:
        raise SessionNotFoundError(f"Chat session '{session_id}' does not exist.")

    if chat_session.status == "completed":
        raise SessionCompletedError("This ordering session has already been completed.")
    if chat_session.status == "closed":
        raise SessionClosedError("This ordering session is closed.")
    if chat_session.status == "expired":
        raise SessionExpiredError("This ordering session has expired due to inactivity.")

    # Check idle TTL
    ttl_delta = timedelta(minutes=settings.SESSION_IDLE_TTL_MINUTES)
    now = datetime.now(timezone.utc)
    last_active = chat_session.last_active
    if isinstance(last_active, datetime):
        if last_active.tzinfo is None:
            last_active = last_active.replace(tzinfo=timezone.utc)

        if (now - last_active) > ttl_delta:
            chat_session.status = "expired"
            try:
                db.commit()
                db.refresh(chat_session)
            except Exception:
                db.rollback()
            raise SessionExpiredError("This ordering session has expired due to inactivity.")

    if slide_activity:
        try:
            chat_session.last_active = now
            db.commit()
            db.refresh(chat_session)
        except Exception:
            db.rollback()

    return chat_session


def pick_preferences(state: dict) -> dict:
    """Return only the preference entries of a conversation state."""
    return {key: state[key] for key in PREFERENCE_KEYS if key in state}


def load_preferences(chat_session: ChatSession) -> dict:
    """Saved preferences of a session, or an empty dict if none were saved."""
    saved = chat_session.preferences
    if not isinstance(saved, dict):
        return {}
    preferences = pick_preferences(saved)
    # Rows saved before the diet values were unified may say "non-veg" or "no-preference".
    if "dietary_preference" in preferences:
        diet = normalize_dietary_preference(preferences["dietary_preference"])
        if diet is None:
            del preferences["dietary_preference"]
        else:
            preferences["dietary_preference"] = diet
    return preferences


def save_preferences(db: DBSession, session_id: UUID, state: dict) -> None:
    """Persist the preferences held in the conversation state."""
    preferences = pick_preferences(state)
    if not preferences:
        return
    try:
        db.execute(
            update(ChatSession)
            .where(ChatSession.id == session_id)
            .values(preferences=preferences)
        )
        db.commit()
    except Exception:
        db.rollback()
        raise


def save_allergies(db: DBSession, session_id: UUID, allergens: list[str]) -> dict:
    """Replace the allergies of an active session and return its saved preferences."""
    chat_session = validate_session_active(db, session_id, slide_activity=True)
    preferences = {
        **load_preferences(chat_session),
        "allergens": sorted(canonical_allergens(allergens)),
        "allergens_asked": True,
    }
    save_preferences(db, session_id, preferences)
    return preferences


def close_chat_session(db: DBSession, session_id: UUID) -> ChatSession:
    """Idempotently close a session. Does not delete orders or cart history."""
    chat_session = get_chat_session(db=db, session_id=session_id)
    if chat_session is None:
        raise SessionNotFoundError(f"Chat session '{session_id}' does not exist.")

    if chat_session.status != "completed":
        chat_session.status = "closed"

    try:
        db.commit()
        db.refresh(chat_session)
        return chat_session
    except Exception:
        db.rollback()
        logger.exception("Failed to close session %s", session_id)
        raise
