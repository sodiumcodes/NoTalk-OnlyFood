"""Answers questions about named dishes and the cafe straight from stored data."""
import re
from decimal import Decimal
from typing import Any

from app.core.dietary import canonical_allergens, has_allergen_conflict
from app.llm.nodes.cafe_info import cafe_answers
from app.llm.state import AgentState

# A short name such as "pizza" can match many dishes; keep the answer readable.
MAX_DISHES = 4
# "Can you make the pizza without milk?" asks about the kitchen, which the menu data can't answer.
_CHANGE_REQUEST = re.compile(r"\b(?:without|leave out|skip|hold|remove|replace|swap)\b", re.IGNORECASE)


def _word_pattern(phrase: str) -> str:
    # Singular and plural forms both match.
    stem = phrase[:-1] if phrase.endswith("s") and len(phrase) > 3 else phrase
    return r"(?<!\w)" + re.escape(stem) + r"(?:e?s)?(?!\w)"


def find_asked_dishes(asked: list[str], query: str, menu: list[dict]) -> list[dict]:
    """Match the dishes a customer asked about against this cafe's menu."""
    found: dict[str, dict] = {}
    for phrase in (p.strip().casefold() for p in asked if p.strip()):
        matches = [i for i in menu if i["name"].casefold() == phrase]
        if not matches:
            matches = [i for i in menu if re.search(_word_pattern(phrase), i["name"], re.IGNORECASE)]
            matches = [i for i in matches if i["is_available"]] or matches
        found.update({i["name"]: i for i in matches})

    # Full names written in the question are matched even if the model did not extract them.
    remaining = query
    for item in sorted(menu, key=lambda i: len(i["name"]), reverse=True):
        remaining, count = re.subn(_word_pattern(item["name"].casefold()), " ", remaining, flags=re.IGNORECASE)
        if count:
            found.setdefault(item["name"], item)
    return list(found.values())


def format_price(price: str) -> str:
    amount = Decimal(str(price))
    return f"₹{int(amount)}" if amount == amount.to_integral_value() else f"₹{amount:.2f}"


def _allergen_answer(item: dict, concerns: list[str]) -> str:
    listed = [a.strip() for a in item.get("allergens") or [] if a.strip()]
    # Blank means "not specified", never "free of allergens".
    if not listed:
        return f"The menu doesn't specify allergens for {item['name']}, so please confirm with our staff."

    answer = f"{item['name']} lists these allergens: {', '.join(listed)}."
    matched = [c for c in concerns if has_allergen_conflict(listed, "", [c])]
    others = [c for c in concerns if c not in matched]
    if matched:
        # "Cheese" is reported as milk, so name the listed allergen and what the customer said.
        named = []
        for concern in matched:
            canonical = ", ".join(sorted(canonical_allergens([concern])))
            named.append(canonical if canonical == concern.casefold() else f"{canonical} ({concern})")
        answer += f" That includes {', '.join(named)}, which you asked about or mentioned."
    # Absence from the list proves nothing, so only staff can answer for these.
    if others:
        answer += f" For {', '.join(others)}, please confirm with our staff."
    return answer


def _diet_answer(item: dict) -> str:
    kinds = {"veg": "is vegetarian", "non_veg": "is non-vegetarian", "egg": "contains egg"}
    kind = kinds.get(item.get("diet_label"))
    if not kind:
        return "The menu doesn't confirm whether it's veg or non-veg, so please check with our staff."
    source = " (based on the menu description)" if "diet_label" in (item.get("inferred_fields") or []) else ""
    return f"It {kind}{source}."


def _detail_answer(item: dict, concerns: list[str]) -> str:
    # Spice and ingredients are only ever what the description itself says.
    description = (item.get("description") or "").strip().rstrip(".")
    parts = [f"{item['name']}: {description}." if description else f"{item['name']} has no description on the menu."]
    if item.get("category"):
        parts.append(f"It's listed under {item['category']}.")
    parts.append(_diet_answer(item))
    allergens = _allergen_answer(item, concerns)
    if "staff" not in allergens:
        allergens += " Please confirm allergens with our staff before ordering."
    parts.append(allergens)
    return " ".join(parts)


def format_either(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"


def _dish_answer(state: AgentState) -> str:
    menu = state.get("cafe_menu", []) or []
    dishes = find_asked_dishes(state.get("asked_dishes") or [], state.get("user_query", ""), menu)
    available = [d for d in dishes if d["is_available"]]

    if not dishes:
        return "I couldn't find that dish on our menu. Could you give me its name as the menu has it, or ask our staff?"
    if not available:
        return f"Sorry, {dishes[0]['name']} is currently unavailable."

    concerns = list(dict.fromkeys(
        a.strip().casefold()
        for a in [*(state.get("asked_allergens") or []), *(state.get("allergens") or [])]
        if a.strip() and a.strip().casefold() != "none"
    ))
    details = state.get("asks_details")
    one_dish = len(available) == 1
    parts = []
    for dish in available[:MAX_DISHES]:
        if state.get("asks_price"):
            parts.append(f"{dish['name']} is {format_price(dish['price'])}.")
        if details and one_dish:
            parts.append(_detail_answer(dish, concerns))
        elif state.get("asks_allergens"):
            parts.append(_allergen_answer(dish, concerns))
    # With the allergens listed there is something to go on; otherwise ask which dish is meant.
    if details and not one_dish and not state.get("asks_allergens"):
        names = format_either([d["name"] for d in available[:MAX_DISHES]])
        parts.append(f"Which one would you like to hear about: {names}?")
    if _CHANGE_REQUEST.search(state.get("user_query", "")) and any(
        has_allergen_conflict(d.get("allergens") or [], "", concerns) for d in available[:MAX_DISHES]
    ):
        parts.append("I can't say whether the kitchen can leave that out, so please ask our staff before ordering.")
    if len(available) > MAX_DISHES:
        parts.append("There are more matches, so tell me which one you mean.")
    # Unavailable dishes are not shown when there is something else to answer.
    if len(available) < len(dishes):
        parts.append("One of the dishes you asked about isn't available today.")
    return " ".join(parts)


def answer_from_data(state: AgentState) -> dict[str, Any]:
    parts = [_dish_answer(state)] if is_dish_question(state) else []
    parts += cafe_answers(state.get("cafe_topics") or [], state.get("cafe_info") or {})
    return {"response": " ".join(parts)}


def needs_data_answer(state: AgentState) -> bool:
    return bool(state.get("cafe_topics")) or is_dish_question(state)


def is_dish_question(state: AgentState) -> bool:
    """True for a price, allergen or detail question that points at particular dishes."""
    asked = state.get("asked_dishes") or []
    facts = state.get("asks_price") or state.get("asks_allergens")
    if not (facts or state.get("asks_details")):
        return False
    if facts and asked:
        return True
    # A detail question that matches nothing is probably general, so it goes to recommendations.
    return bool(find_asked_dishes(asked, state.get("user_query", ""), state.get("cafe_menu", []) or []))
