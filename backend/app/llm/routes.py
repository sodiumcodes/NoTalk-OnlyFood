from app.llm.nodes.dish_info_node import needs_data_answer
from app.llm.state import AgentState


def route_after_user_input(state: AgentState) -> str:
    """Route conversation after customer input analysis."""
    # Fixed answers: neither the cart, the search nor the reply model sees these.
    if state.get("manipulation") or state.get("intent") == "off_topic":
        return "refuse"

    # Only a cart request may change the cart. "Add something cheaper" has to search first.
    if state.get("intent") == "cart_action" and (state.get("cart_actions") or not state.get("wants_cheaper")):
        return "cart"

    # Dish and cafe facts come from stored data, not from the reply model.
    if needs_data_answer(state):
        return "dish_info"

    # Never search when the customer has allergies but has not said which.
    if state.get("allergies_unnamed") and not state.get("allergens"):
        return "ask_allergens"

    # "Something cheaper" needs a new search however the message was classified.
    if state.get("wants_cheaper"):
        return "retrieve"

    intent = state.get("intent", "unclear")

    # Greetings, general questions and preference updates need no menu retrieval.
    if intent in ("greeting", "small_talk", "general_question", "preference_only", "unclear"):
        return "respond"

    # Menu-related requests route directly to retrieval (the response node asks about diet first if the dishes differ).
    if intent in ("recommendation", "menu_question"):
        return "retrieve"

    # Unclear input gets one short question from the reply model, which knows the conversation.
    return "respond"
