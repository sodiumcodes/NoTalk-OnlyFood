import re
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

class OrderItemResponse(BaseModel):
    """Snapshot details of an ordered item."""
    model_config = ConfigDict(from_attributes=True)
    menu_item_id: int | None = None
    item_name: str
    unit_price: Decimal
    quantity: int
    line_total: Decimal
    special_request: str | None = None
    # The dish's listed allergens; filled in for staff views only (None = not looked up).
    allergens: list[str] | None = None

TABLE_MIN, TABLE_MAX = 1, 50
NAME_MAX_LEN = 50
_PHONE_SEPARATORS = re.compile(r"[\s\-().]")
_PHONE_RE = re.compile(r"^\+?\d{10,15}$")


class OrderCreateRequest(BaseModel):
    """Payload for placing an order with validation per order type."""
    session_id: UUID
    order_type: Literal["dine_in", "takeaway"]
    cart_version: int = Field(ge=1)
    # Whole number 1-50; digit strings like "24" are accepted, anything else is rejected.
    table_number: int | None = None
    customer_name: str | None = None
    # Takeaway phone number.
    contact: str | None = None
    # Random id the browser keeps across visits, so the same customer can reuse their table.
    device_id: UUID | None = None

    @field_validator("table_number", mode="before")
    @classmethod
    def parse_table_number(cls, v):
        if v is None or v == "":
            return None
        if isinstance(v, bool):
            raise ValueError("Table number must be a whole number from 1 to 50.")
        if isinstance(v, str):
            v = v.strip()
            if not v.isdigit():
                raise ValueError("Table number must be a whole number from 1 to 50.")
            v = int(v)
        if not isinstance(v, int) or not TABLE_MIN <= v <= TABLE_MAX:
            raise ValueError("Table number must be a whole number from 1 to 50.")
        return v

    @model_validator(mode="after")
    def validate_order_type_details(self) -> "OrderCreateRequest":
        # Enforce exact contact/table presence matching DB constraints
        if self.order_type == "dine_in":
            if self.table_number is None:
                raise ValueError("table_number is required for dine-in orders.")
            self.contact = None
            self.customer_name = None
        elif self.order_type == "takeaway":
            name = " ".join((self.customer_name or "").split())
            if not name:
                raise ValueError("customer_name is required for takeaway orders.")
            if len(name) > NAME_MAX_LEN:
                raise ValueError(f"customer_name must be at most {NAME_MAX_LEN} characters.")
            phone = _PHONE_SEPARATORS.sub("", self.contact or "")
            if not _PHONE_RE.match(phone):
                raise ValueError("contact must be a valid phone number (10-15 digits).")
            self.customer_name = name
            self.contact = phone
            self.table_number = None
        return self

class OrderResponse(BaseModel):
    """Structured response returned upon successful order placement."""
    model_config = ConfigDict(from_attributes=True)
    order_id: int
    status: str
    order_type: str
    table_number: str | None = None
    customer_name: str | None = None
    contact: str | None = None
    total: Decimal
    items: list[OrderItemResponse]
    access_token: str | None = None
    created_at: datetime | None = None
    cancelled_at: datetime | None = None
    cancel_deadline: datetime | None = None
    allergy_edit_deadline: datetime | None = None
    server_time: datetime | None = None
    # Allergies the customer declared during the visit ([] when none).
    declared_allergens: list[str] = Field(default_factory=list)
    message: str = "Your order is placed. Our staff will share the final bill and payment QR with you."
