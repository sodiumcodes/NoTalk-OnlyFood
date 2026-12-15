from uuid import UUID
from typing import Literal
from pydantic import BaseModel, Field

from app.schemas.chat_schema import SavedPreferences


class SessionCreateRequest(BaseModel):
    """Payload to bind a new customer session to a specific cafe."""

    cafe_id: str = Field(min_length=1, max_length=64)


class SessionCreateResponse(BaseModel):
    session_id: UUID
    cafe_id: str


class SessionStatusResponse(BaseModel):
    session_id: UUID
    cafe_id: str | None = None
    status: Literal["active", "completed", "closed", "expired"]
    # Only for an active session, so a reloaded page shows the same filters.
    preferences: SavedPreferences | None = None
