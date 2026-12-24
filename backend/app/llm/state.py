from typing import Annotated, Literal, TypedDict
from langgraph.graph.message import add_messages
from app.core.dietary import DietaryPreference

Intent = Literal[
    "greeting",
    "small_talk",
    "recommendation",
    "menu_question",
    "general_question",
    "preference_only",
    "cart_action",
    "off_topic",
    "unclear",
]


class AgentState(TypedDict, total=False):
    # Conversation history
    messages: Annotated[list, add_messages]

    # Cafe context for scoping and prompt personalization
    cafe_id: str
    cafe_name: str
    cafe_tagline: str | None
    cafe_cuisine: str | None
    # The cafe's stored details, such as opening hours and Wi-Fi
    cafe_info: dict
    # Name, availability, price and allergens of every dish of the cafe
    cafe_menu: list[dict]

    # Per-turn input
    user_query: str
    selected_options: dict | None  # answers from option buttons; they win over the text for that turn
    cart_lines: list[dict]  # name + allergens of current cart lines, for the allergy follow-up

    intent: Intent
    manipulation: bool  # the message tries to change how the bot works (per turn)

    # Preferences are optional. Defaults: no diet preference, no allergens, nothing asked yet.
    dietary_preference: DietaryPreference
    allergens: list[str]  # canonical names; empty means none declared
    dietary_asked: bool
    allergens_asked: bool

    # What the latest message asks (per turn)
    allergies_unnamed: bool  # "I have allergies" without saying which
    asks_price: bool
    asks_allergens: bool
    asks_details: bool
    asked_dishes: list[str]
    asked_allergens: list[str]
    cafe_topics: list[str]
    # The complete search request, and whether it asks for a lower price
    search_query: str
    wants_cheaper: bool
    # Cart changes the latest message asks for
    cart_actions: list[dict]

    # Retrieval results; price_limited is True when the search was limited to cheaper dishes
    retrieved_items: list[dict]
    price_limited: bool
    showing_specials: bool
    # Id and name of the dishes last shown, in the order shown (kept across turns)
    last_suggested: list[dict]
    # The search that waits for the answer to the diet question
    pending_query: str
    # The special request noted in the last reply, for an "okay" that follows it
    noted_request: str

    # Per-turn output
    response: str
    options: dict | None
