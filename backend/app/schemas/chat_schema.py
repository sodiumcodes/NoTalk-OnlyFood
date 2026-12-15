from decimal import Decimal
from uuid import UUID
from datetime import datetime
from typing import Literal
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)
from app.core.config import settings
from app.core.dietary import DietaryPreference, normalize_dietary_preference
from app.schemas.cart_schema import CartResponse


def clean_allergens(value: list[str]) -> list[str]:
    cleaned = [item.strip() for item in value if item.strip()]
    if any(len(item) > 50 for item in cleaned):
        raise ValueError("Each allergen name must be at most 50 characters.")
    return cleaned


class AllergiesUpdate(BaseModel):
    """The complete list of allergies chosen at checkout; empty means none."""
    allergens: list[str] = Field(max_length=20)

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, value: list[str]) -> list[str]:
        return clean_allergens(value)


class SelectedOptions(BaseModel):
    """Validated structured options selected by the user via UI chips."""
    dietary: DietaryPreference | None = None
    allergens: list[str] | None = Field(default=None, max_length=20)

    @field_validator("dietary", mode="before")
    @classmethod
    def normalize_dietary(cls, value):
        # Older clients send "non-veg" / "no-preference".
        if value is None:
            return None
        normalized = normalize_dietary_preference(value)
        if normalized is None:
            raise ValueError("Unsupported dietary preference.")
        return normalized

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else clean_allergens(value)


# Schema for incoming chat requests from the client.
class ChatRequest(BaseModel):
    session_id: UUID
    # Message sent by the user.
    message: str = Field(
        min_length=1,
        max_length=settings.MAX_MESSAGE_LENGTH,
    )
    # Optional structured options selected by user (e.g. dietary or allergen choices)
    selected_options: SelectedOptions | None = None

    # Custom validator that runs BEFORE Pydantic's normal validation.
    @field_validator("message", mode="before")
    @classmethod
    def clean_message(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value

class ChatSuggestion(BaseModel):
    """Structured menu item suggestion returned alongside assistant reply."""
    item_id: int
    name: str
    price: Decimal
    diet_label: str | None = None
    allergens: list[str] | None = None
    image_url: str | None = None
    description: str | None = None

    @classmethod
    def from_item(cls, item: dict) -> "ChatSuggestion":
        fields = ("name", "price", "diet_label", "allergens", "image_url", "description")
        return cls(item_id=item["id"], **{field: item.get(field) for field in fields})


class SelectableOptionItem(BaseModel):
    """An individual selectable button or chip option."""
    label: str
    value: str


class SelectableOptionGroup(BaseModel):
    """Group of selectable options presented to the user in chat."""
    key: str  # e.g. "dietary", "allergens"
    type: Literal["single_select", "multi_select"]
    options: list[SelectableOptionItem]


# Schema for the response returned by the backend to the client.
class SavedPreferences(BaseModel):
    """The diet and allergy answers the backend is using, so the client shows the same filters."""
    dietary_preference: DietaryPreference = "no_preference"
    allergens: list[str] = Field(default_factory=list)
    allergens_asked: bool = False

    @classmethod
    def from_state(cls, state: dict) -> "SavedPreferences":
        return cls(
            dietary_preference=state.get("dietary_preference") or "no_preference",
            allergens=list(state.get("allergens") or []),
            allergens_asked=bool(state.get("allergens_asked")),
        )


class ChatResponse(BaseModel):
    session_id: UUID
    response: str
    suggestions: list[ChatSuggestion] = Field(default_factory=list)
    options: SelectableOptionGroup | None = None
    cart: CartResponse | None = None
    preferences: SavedPreferences | None = None

class ChatMessageResponse(BaseModel):
    """Schema representing one persisted conversation message."""
    
    model_config = ConfigDict(from_attributes=True)
    id: int
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime


class ChatHistoryResponse(BaseModel):
    """Schema for retrieving a session's conversation history."""

    session_id: UUID
    messages: list[ChatMessageResponse]
