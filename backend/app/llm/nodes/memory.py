"""What the bot remembers within a visit: recent messages and the dishes last suggested."""
from decimal import Decimal

from langchain_core.messages import BaseMessage, HumanMessage

from app.core.config import settings
from app.llm.nodes.dish_info_node import find_asked_dishes
from app.llm.state import AgentState


def recent_history(state: AgentState) -> list[BaseMessage]:
    """The last few messages before the one being answered."""
    messages = list(state.get("messages") or [])
    if messages and isinstance(messages[-1], HumanMessage):
        messages.pop()
    limit = settings.CHAT_HISTORY_LIMIT
    return messages[-limit:] if limit > 0 else []


def suggestions_note(state: AgentState) -> str:
    """The dishes last shown, numbered as on screen, so "the second one" can be resolved."""
    shown = state.get("last_suggested") or []
    if not shown:
        return ""
    listed = "\n".join(f"{n}. {dish['name']}" for n, dish in enumerate(shown, start=1))
    return f"\n\nDishes last shown to the customer, in order:\n{listed}"


def cart_note(state: AgentState) -> str:
    """The cart, so "does it have cheese?" right after adding a dish from its card can be resolved."""
    names = [line["name"] for line in state.get("cart_lines") or [] if line.get("name")]
    if not names:
        return ""
    return "\n\nItems in the customer's cart, in the order they were first added:\n" + "\n".join(f"- {n}" for n in names)


def price_ceiling(state: AgentState) -> Decimal | None:
    """The price "something cheaper" has to beat, taken from this cafe's menu data."""
    menu = state.get("cafe_menu") or []
    named = find_asked_dishes(state.get("asked_dishes") or [], state.get("user_query", ""), menu)
    names = {d["name"] for d in named} or {d["name"] for d in state.get("last_suggested") or []}
    prices = [Decimal(str(item["price"])) for item in menu if item["name"] in names]
    return min(prices) if prices else None
