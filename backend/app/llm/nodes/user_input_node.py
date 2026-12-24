import json
import re
import logging
from typing import Any, Callable
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from app.core.dietary import (
    ALLERGY_QUESTION_OPTIONS,
    DIETARY_QUESTION_OPTIONS,
    avoid_set,
    canonical_allergens,
    normalize_dietary_preference,
)
from app.core.guardrails import (
    FIXED_REFUSAL,
    OFF_TOPIC_RESPONSE,
    build_fallback_reply,
    find_reply_problem,
    validate_output,
)
from app.llm.models import ChatReply, UserInputAnalysis
from app.llm.nodes.memory import cart_note, price_ceiling, recent_history, suggestions_note
from app.llm.state import AgentState
from app.llm.prompts import USER_INPUT_PROMPT, build_response_system_prompt
from app.services.specials_service import todays_specials

logger = logging.getLogger(__name__)

NO_ALLERGY_ANSWERS = {"none", "no", "no allergies"}

# The first answer plus one retry.
REPLY_ATTEMPTS = 2


def option_group(key: str, group_type: str, pairs: list[tuple[str, str]]) -> dict:
    return {
        "key": key,
        "type": group_type,
        "options": [{"label": label, "value": value} for label, value in pairs],
    }


def allergy_question() -> dict:
    return option_group("allergens", "multi_select", ALLERGY_QUESTION_OPTIONS)


def apply_preferences(
    state: AgentState, dietary: Any = None, allergens: Any = None, replace_allergens: bool = False
) -> dict[str, Any]:
    """Merge newly stated preferences into state. None means "not mentioned", so earlier answers are kept."""
    updates: dict[str, Any] = {}

    preference = normalize_dietary_preference(dietary)
    if preference:
        updates["dietary_preference"] = preference
        updates["dietary_asked"] = True

    if allergens is not None:
        values = [allergens] if isinstance(allergens, str) else list(allergens)
        named = canonical_allergens(v for v in values if str(v).strip().casefold() not in NO_ALLERGY_ANSWERS)
        # An explicit "none" clears earlier allergens; typed ones add to them. The chips show the
        # saved ones already selected, so a tapped answer is the complete list.
        earlier = set() if replace_allergens else set(state.get("allergens", []))
        updates["allergens"] = sorted(earlier | named) if named else []
        updates["allergens_asked"] = True

    return updates


def _checked_reply(reply_llm, messages: list, state: AgentState) -> str | None:
    """Return a reply that passes validation, or None if no attempt did."""
    retrieved = state.get("retrieved_items", []) or []
    cafe_menu = state.get("cafe_menu", []) or []

    for _ in range(REPLY_ATTEMPTS):
        try:
            result = reply_llm.invoke(messages)
        except ValueError as exc:
            # Unreadable output counts as a failed attempt. Outages are left to raise.
            problem = f"The output could not be read ({type(exc).__name__})."
        else:
            problem = find_reply_problem(
                result.reply,
                result.mentioned_dishes,
                retrieved,
                cafe_menu,
                state.get("user_query", ""),
                cafe_name=state.get("cafe_name") or "",
                cafe_text=f"{state.get('cafe_cuisine') or ''} {state.get('cafe_tagline') or ''}",
            )
            if problem is None:
                # Swaps in the standard message if the dish asked about is unavailable.
                return validate_output(result.reply, cafe_menu)

        logger.warning("Rejected a generated reply: %s", problem)
        messages = [*messages, HumanMessage(content=f"Your previous reply was rejected: {problem} Write it again.")]
    return None


# --------------------------------------------------
# User input understanding node
# --------------------------------------------------

# "how much is…", "what's the price of…", "what does it cost"
PRICE_QUESTION = re.compile(r"\bhow\s+much\b|\bprice\s+(?:of|for)\b|\bwhat(?:'s|\s+is)\s+the\s+price\b|\bcosts?\b\s*\??$", re.I)


# Asking for a lower price is a question about the cafe's pricing, not a menu search.
DISCOUNT_REQUEST = re.compile(r"\bdiscounts?\b|\bcoupons?\b|\bpromo(?:\s*code)?\b|\bfor\s+free\b|\bfree\s+of\s+cost\b", re.I)


# A message that only acknowledges the last reply. The model tends to read these as a greeting.
ACKNOWLEDGEMENT = re.compile(
    r"(?:(?:oh|ah|hmm+|ok(?:ay)?|k|cool|great|nice|perfect|alright|all right|fine|sure|got it|thanks?|thank you|thx|"
    r"good|no problem|np)[\s,.!]*)+", re.I,
)


def build_user_input_node(llm):

    structured_llm = llm.with_structured_output(UserInputAnalysis)

    def process_user_input(state: AgentState) -> dict[str, Any]:
        # Per-turn outputs start empty so earlier suggestions or option buttons are not re-sent.
        updates: dict[str, Any] = {
            "retrieved_items": [], "options": None, "pending_query": "", "noted_request": "",
        }

        # Button answers are explicit, so they are applied first and win over the text this turn.
        chosen = state.get("selected_options") or {}
        updates.update(apply_preferences(state, chosen.get("dietary"), chosen.get("allergens"), replace_allergens=True))

        user_query = state.get("user_query", "").strip()
        if not user_query:
            updates.update({"intent": "unclear", "manipulation": False})
            return updates

        # Interpret the latest message, with earlier ones to resolve what it refers to.
        history = recent_history(state)
        latest = HumanMessage(content=user_query)
        result = structured_llm.invoke(
            [SystemMessage(content=USER_INPUT_PROMPT + suggestions_note(state) + cart_note(state)), *history, latest]
        )
        # An old message must not set a preference, so any found is re-read from the latest one alone.
        preferences = result
        if history and (result.dietary_preference or result.allergens is not None or result.allergies_unnamed):
            preferences = structured_llm.invoke([SystemMessage(content=USER_INPUT_PROMPT), latest])

        stated_allergens = preferences.allergens
        if preferences.allergies_unnamed and not stated_allergens:
            # "I have allergies" is not "no allergies": wait until they are named.
            stated_allergens = None
        updates.update(apply_preferences(
            {**state, **updates},
            None if chosen.get("dietary") is not None else preferences.dietary_preference,
            None if chosen.get("allergens") is not None else stated_allergens,
        ))

        intent = result.intent
        if DISCOUNT_REQUEST.search(user_query) and intent in ("recommendation", "menu_question"):
            intent = "general_question"
        elif intent in ("greeting", "unclear") and ACKNOWLEDGEMENT.fullmatch(user_query):
            intent = "small_talk"
        elif intent == "off_topic":
            # Anything about food, the order or the cafe in the message wins over the small talk around it.
            if result.cart_actions:
                intent = "cart_action"
            elif result.asked_dishes or result.cafe_topics:
                intent = "menu_question"
            elif preferences.dietary_preference or preferences.allergens is not None or preferences.allergies_unnamed:
                intent = "preference_only"

        cheaper = result.wants_cheaper
        updates.update({
            "intent": intent,
            "manipulation": bool(result.manipulation),
            # Still needed for this reply: "okay" right after a special request was noted.
            "noted_request": (state.get("noted_request") or "") if intent == "small_talk" else "",
            "allergies_unnamed": bool(preferences.allergies_unnamed) and chosen.get("allergens") is None,
            # The model sometimes misses a plain price question, and then the reply model may not state prices.
            "asks_price": (result.asks_price or bool(PRICE_QUESTION.search(user_query))) and not cheaper,
            "asks_allergens": result.asks_allergens and not cheaper,
            "asks_details": result.asks_details and not cheaper,
            "wants_cheaper": cheaper,
            "cart_actions": [a.model_dump() for a in result.cart_actions],
            # Without history the customer's own words are already complete.
            "search_query": result.search_query.strip() if history else "",
            "cafe_topics": result.cafe_topics,
            "asked_dishes": result.asked_dishes,
            "asked_allergens": result.asked_allergens,
        })

        # The customer was asked about diet before seeing any dish: now run the search they wanted.
        pending = state.get("pending_query")
        if pending:
            if updates["allergies_unnamed"]:
                updates["pending_query"] = pending
            elif chosen.get("dietary") is not None or intent in ("preference_only", "unclear", "small_talk"):
                updates.update({"intent": "recommendation", "search_query": pending})
        return updates

    return process_user_input


# --------------------------------------------------
# Clarification and allergy questions
# --------------------------------------------------

def refuse(state: AgentState) -> dict[str, Any]:
    """Fixed reply to an off-topic message or an attempt to change how the bot works."""
    return {"response": FIXED_REFUSAL if state.get("manipulation") else OFF_TOPIC_RESPONSE}


def ask_allergens(state: AgentState) -> dict[str, Any]:
    """Ask which specific allergens the customer has when none were named."""
    return {
        "response": (
            "Of course — I want to keep your order safe. "
            "Which specific allergens should I avoid for you (for example: milk/dairy, gluten, peanuts, tree nuts, egg, soy)?"
        ),
        "options": allergy_question(),
    }


# --------------------------------------------------
# Menu retrieval node
# --------------------------------------------------

# "What are today's specials?", but not "a special request"
SPECIALS_REQUEST = re.compile(r"\bspecials\b|\btoday'?s\s+special\b|\bspecial\s+today\b", re.I)


def build_retrieval_node(retrieval_fn: Callable[..., list[dict]]):

    def retrieve_menu(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        # A search would return any dishes; the specials are the ones shown when the chat opened.
        if SPECIALS_REQUEST.search(state.get("user_query", "")):
            items = todays_specials(
                config["configurable"]["db"],
                state.get("cafe_id", ""),
                state.get("dietary_preference", "no_preference"),
                state.get("allergens", []),
            )
            return {"retrieved_items": items, "price_limited": False, "showing_specials": True}

        ceiling = price_ceiling(state) if state.get("wants_cheaper") else None
        limits = {} if ceiling is None else {"max_price": ceiling}

        items = retrieval_fn(
            dietary_preference=state.get("dietary_preference", "no_preference"),
            allergens=state.get("allergens", []),
            query=state.get("search_query") or state.get("user_query", ""),
            cafe_id=state.get("cafe_id", ""),
            **limits,
        )

        # last_suggested is set by the response node, once it knows which cards are shown.
        return {"retrieved_items": items, "price_limited": ceiling is not None, "showing_specials": False}

    return retrieve_menu


# --------------------------------------------------
# Response generation node
# --------------------------------------------------

def build_response_generation_node(llm):

    reply_llm = llm.with_structured_output(ChatReply)

    def generate_response(state: AgentState) -> dict[str, Any]:

        intent = state.get("intent", "unclear")
        dietary_asked = state.get("dietary_asked", False)
        options = None
        cheaper_search = state.get("wants_cheaper") and state.get("price_limited")

        if cheaper_search and not state.get("retrieved_items"):
            return {
                "response": (
                    "I couldn't find anything cheaper than that to suit you. "
                    "Want to try a different kind of dish?"
                ),
                "dietary_asked": dietary_asked,
            }

        retrieved = state.get("retrieved_items", []) or []
        searched = intent in ("recommendation", "menu_question") or bool(state.get("wants_cheaper"))
        if searched:
            menu_context = json.dumps(retrieved, ensure_ascii=False, default=str)
        else:
            # An empty list reads as "nothing matched", and the model would tell the customer so.
            menu_context = (
                "(No menu search was run for this message. Do not name any dish and do not say whether "
                "dishes match; just respond to what the customer said and invite them to ask for something.)"
            )
        user_query = state.get("user_query", "")
        dietary_preference = state.get("dietary_preference", "no_preference")
        allergens = state.get("allergens", [])

        specials = searched and bool(state.get("showing_specials"))

        # Ask about diet before showing dishes, only when candidates really differ, and never twice.
        candidate_diets = {
            item.get("diet_label")
            for item in retrieved
            if item.get("diet_label") in ("veg", "non_veg", "egg")
        }
        ask_dietary = (
            intent == "recommendation"
            and not state.get("wants_cheaper")
            and not specials
            and dietary_preference == "no_preference"
            and not dietary_asked
            and len(candidate_diets) > 1
        )

        price_note = (
            "\n\nThe system has checked that these items cost less than what the customer was comparing with."
            if cheaper_search else ""
        )

        if specials:
            price_note = "\n\nThese items are today's specials."

        jit_instruction = ""
        if ask_dietary:
            dietary_asked = True
            # The dishes are held back until the answer, so the reply must not name any.
            retrieved = []
            menu_context = "(There are matching dishes. They will be shown once the customer answers.)"
            jit_instruction = (
                "\n\nInstruction: Do not name any dish yet and do not say whether dishes match. "
                "In one short sentence, warmly ask whether they prefer veg, non-veg or egg "
                "so you can show them the right dishes."
            )
            options = option_group("dietary", "single_select", DIETARY_QUESTION_OPTIONS)

        noted_request = state.get("noted_request") or ""
        if noted_request:
            jit_instruction = (
                f'\n\nInstruction: You have just noted the special request "{noted_request}" and said it can\'t be '
                "promised. The customer is acknowledging that. In one or two short sentences, tell them that to be "
                "sure of it they can speak to our staff, and apologise for any inconvenience. Do not greet them, "
                "do not promise the request and do not name the dish."
            )

        system_prompt = build_response_system_prompt(
            cafe_name=state.get("cafe_name") or "our cafe",
            cafe_tagline=state.get("cafe_tagline"),
            cafe_cuisine=state.get("cafe_cuisine"),
        )

        messages = [
            SystemMessage(content=system_prompt),
            *recent_history(state),
            HumanMessage(
                content=(
                    f"Customer query:\n{user_query}\n\n"
                    f"Customer intent: {intent}\n\n"
                    f"Retrieved menu items:\n{menu_context}\n\n"
                    f"Dietary preference: {dietary_preference}\n"
                    f"Declared allergens: {', '.join(allergens) if allergens else 'none declared'}"
                    f"{price_note}"
                    f"{jit_instruction}"
                )
            ),
        ]

        response_text = _checked_reply(reply_llm, messages, state) or build_fallback_reply(
            intent=intent,
            retrieved_items=retrieved,
            cafe_menu=state.get("cafe_menu", []) or [],
            cafe_name=state.get("cafe_name") or "our cafe",
            has_allergies=bool(allergens),
            ask_dietary=ask_dietary,
            noted_request=noted_request,
        )

        updates = {
            "response": response_text,
            "dietary_asked": dietary_asked,
            "options": options,
            "pending_query": (state.get("search_query") or user_query) if ask_dietary else "",
            # Said once, so a second "okay" does not repeat it.
            "noted_request": "",
        }
        shown = retrieved if specials else cards_to_show(
            intent, bool(state.get("wants_cheaper")), retrieved, response_text
        )
        updates["retrieved_items"] = shown
        # Numbered as on screen, so "the second one" means the second card. No cards keeps the earlier list.
        if shown:
            updates["last_suggested"] = [{"id": i.get("id"), "name": i["name"]} for i in shown]
        return updates

    return generate_response


def cards_to_show(intent: str, wants_cheaper: bool, retrieved: list[dict], reply: str) -> list[dict]:
    """Dish cards belong to suggestions; for other answers only the dishes the reply names get a card."""
    if intent == "recommendation" or wants_cheaper:
        return retrieved
    text = reply.casefold()
    return [item for item in retrieved if item.get("name") and item["name"].casefold() in text]


# --------------------------------------------------
# Follow-up node: cart allergen warnings
# --------------------------------------------------

def add_follow_ups(state: AgentState) -> dict[str, Any]:
    text = state.get("response", "")
    cart_lines = state.get("cart_lines") or []

    declared = state.get("allergens") or []
    avoid = avoid_set(declared)
    conflicts, unspecified = [], []
    # Repeat the cart notes only when the cart or the allergies are what this message is about.
    chosen = state.get("selected_options") or {}
    show_cart_notes = (
        state.get("intent") in ("cart_action", "preference_only")
        or chosen.get("allergens") is not None
    )
    for line in cart_lines if show_cart_notes else []:
        overlap = canonical_allergens(line.get("allergens")) & avoid
        if overlap:
            conflicts.append(f"{line['name']} ({', '.join(sorted(overlap))})")
        elif declared and not line.get("allergens"):
            # Blank allergens means not specified, never allergen-free.
            unspecified.append(line["name"])
    if conflicts:
        text += f"\n\n⚠️ Note: Item in your cart contains an ingredient you reported: {'; '.join(conflicts)}."
    if unspecified:
        text += (
            f"\n\n⚠️ Note: Allergens are not specified for {', '.join(unspecified)} — "
            "please confirm with our staff."
        )

    return {
        "response": text,
        "messages": [AIMessage(content=text)],
    }
