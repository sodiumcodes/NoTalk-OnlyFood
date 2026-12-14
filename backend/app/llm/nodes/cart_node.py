"""Applies cart requests made by chat. Every change goes through the cart service.

Placing an order is not possible here: only the Confirm button does that.
"""
from typing import Any, Callable
from uuid import UUID

from langchain_core.runnables import RunnableConfig

from app.core.config import settings
from app.errors.cart_error import CartValidationError, StaleCartError
from app.errors.menu_error import MenuItemNotFoundError
from app.llm.nodes.dish_info_node import (
    MAX_DISHES,
    answer_from_data,
    find_asked_dishes,
    format_either,
    format_price,
    needs_data_answer,
)
from app.llm.state import AgentState
from app.schemas.cart_schema import CartResponse
from app.services import cart_service

# Matches the limit of the cart API.
NOTE_MAX_LENGTH = 255

ASK_WHICH_CHANGE = "Tell me the dish and how many, and I'll update your cart."
ASK_ALLERGENS = (
    "Before I add anything, which allergens should I avoid for you? "
    "Tell me, then ask me to add it again."
)


def _match(phrase: str, dishes: list[dict]) -> list[dict]:
    # The phrase may carry extra words around a full dish name.
    return find_asked_dishes([phrase], "", dishes) or find_asked_dishes([], phrase, dishes)


def _apply(db, session_id: UUID, change: Callable[[CartResponse], str]) -> str:
    """Run a change against the latest cart, trying once more if it moved underneath."""
    for _ in range(2):
        try:
            return change(cart_service.get_cart(db, session_id))
        except StaleCartError:
            continue
        except (CartValidationError, MenuItemNotFoundError):
            return "I couldn't make that change. Please check your cart and try again."
    return "Your cart changed while I was updating it. Please check it and ask me again."


def _limit_answer() -> str:
    return (
        f"I can only put {settings.CART_MAX_QUANTITY} of one dish in the cart, "
        "so please ask our staff for more. I haven't changed that one."
    )


def _noted(note: str) -> str:
    return f' I\'ve noted "{note}" for our staff, though I can\'t promise it.'


def _add(db, session_id: UUID, action: dict, menu: list[dict]) -> str:
    dish = (action.get("dish") or "").strip()
    if not dish:
        return ASK_WHICH_CHANGE
    matches = _match(dish, menu)
    # Names the customer typed are not echoed: they may not be dishes of this cafe.
    if not matches:
        return "I couldn't find one of those on our menu. Could you give me the name as the menu has it?"
    available = [d for d in matches if d["is_available"]]
    if not available:
        return "Sorry, a dish you asked for isn't available today, so I haven't added it."
    if len(available) > 1:
        return f"Which would you like: {format_either([d['name'] for d in available[:MAX_DISHES]])}?"

    item = available[0]
    quantity = action.get("quantity")
    count = 1 if quantity is None else quantity
    note = (action.get("note") or "").strip() or None
    if count < 1:
        return ASK_WHICH_CHANGE
    if note and len(note) > NOTE_MAX_LENGTH:
        return "That note is too long. Could you shorten it?"

    def change(cart: CartResponse) -> str:
        held = next((l.quantity for l in cart.lines if l.item_id == item["id"]), 0)
        if held + count > settings.CART_MAX_QUANTITY:
            return _limit_answer()
        updated = cart_service.add_item(db, session_id, item["id"], count, note, cart.version)
        total = next(l.quantity for l in updated.lines if l.item_id == item["id"])
        answer = f"I've added {count} × {item['name']}, so you have {total} in your cart."
        if quantity is None:
            answer += " Just say if you want more."
        return answer + (_noted(note) if note else "")

    return _apply(db, session_id, change)


def _change_line(db, session_id: UUID, action: dict) -> str:
    """Remove, re-count or annotate a dish that is already in the cart."""
    kind, quantity = action["action"], action.get("quantity")
    dish = (action.get("dish") or "").strip()
    if not dish:
        return "Which dish in your cart do you mean?"

    def change(cart: CartResponse) -> str:
        entries = [{"name": l.name, "is_available": True, "line": l, "item_id": l.item_id} for l in cart.lines]
        entries += [{"name": u.name, "is_available": False, "line": None, "item_id": u.item_id}
                    for u in cart.unavailable_lines]
        matches = _match(dish, entries)
        if not matches:
            offer = " Would you like me to add it?" if kind != "remove" else ""
            return f"That isn't in your cart.{offer}"
        if len(matches) > 1:
            return f"Which one do you mean: {format_either([m['name'] for m in matches[:MAX_DISHES]])}?"

        found = matches[0]
        line = found["line"]

        def update(new_quantity: int | None, note: str | None = None) -> None:
            cart_service.update_item(db, session_id, found["item_id"], new_quantity, note, cart.version)

        if line is None:
            if kind != "remove" and quantity != 0:
                return "That dish is no longer available, so I can only remove it."
            update(0)
            return "I've removed the item that's no longer available."

        if kind == "set_note":
            note = action.get("note")
            if note is None:
                return f"What should I note for {line.name}?"
            note = note.strip()
            if len(note) > NOTE_MAX_LENGTH:
                return "That note is too long. Could you shorten it?"
            update(None, note)
            return f"{line.name}:{_noted(note)}" if note else f"I've cleared the note on {line.name}."

        if kind == "remove":
            # "Remove one" lowers the count; no number takes the whole line off.
            new_quantity = max(line.quantity - quantity, 0) if quantity and quantity > 0 else 0
        else:
            if quantity is None or quantity < 0:
                return f"How many {line.name} would you like?"
            if quantity > settings.CART_MAX_QUANTITY:
                return _limit_answer()
            new_quantity = quantity
        update(new_quantity)
        if new_quantity == 0:
            return f"Removed {line.name} from your cart."
        return f"Done, {line.name} is now {new_quantity} in your cart."

    return _apply(db, session_id, change)


def _review(db, session_id: UUID) -> str:
    cart = cart_service.get_cart(db, session_id)
    gone = (
        " Your cart also has an item that's no longer available; please remove it before ordering."
        if cart.unavailable_lines else ""
    )
    if not cart.lines:
        return "Your cart is empty at the moment. What would you like?" + gone
    lines = []
    for line in cart.lines:
        note = f', note: "{line.special_request}"' if line.special_request else ""
        lines.append(f"{line.quantity} × {line.name} ({format_price(line.line_total)}{note})")
    return (
        f"Here's your cart: {'; '.join(lines)}. Total: {format_price(cart.total)}.{gone} "
        "When you're ready, press Confirm to place the order; I can't place it from chat."
    )


def handle_cart(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    actions = state.get("cart_actions") or []
    parts: list[str] = []
    updates: dict[str, Any] = {}
    if actions:
        configurable = config["configurable"]
        # The database session travels in the config so it is never saved in state.
        db, session_id = configurable["db"], UUID(configurable["thread_id"])
        menu = state.get("cafe_menu") or []
        unnamed_allergy = state.get("allergies_unnamed") and not state.get("allergens")
        for action in actions:
            if action["action"] == "review":
                parts.append(_review(db, session_id))
            elif action["action"] != "add":
                parts.append(_change_line(db, session_id, action))
            elif unnamed_allergy:
                parts.append(ASK_ALLERGENS)
            else:
                parts.append(_add(db, session_id, action, menu))
        # The follow-up step checks the updated cart for allergens.
        cart = cart_service.cart_snapshot(db, session_id, cafe_id=state.get("cafe_id"))
        updates["cart_lines"] = [{"name": line.name, "allergens": line.allergens} for line in cart.lines]
        # Only a note that was really saved is followed up, so it is read back from the cart.
        notes = [(a.get("note") or "").strip() for a in actions if a["action"] in ("add", "set_note")]
        saved = {line.special_request for line in cart.lines}
        updates["noted_request"] = ", ".join(dict.fromkeys(n for n in notes if n and n in saved))
    else:
        parts.append(ASK_WHICH_CHANGE)

    # A question asked in the same message is answered too.
    if needs_data_answer(state):
        parts.append(answer_from_data(state)["response"])
    return {**updates, "response": " ".join(dict.fromkeys(parts))}
