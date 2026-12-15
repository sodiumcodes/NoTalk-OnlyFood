"""Replies that went wrong in real chats: missed price questions, "it" after a card add, canned or
off-topic answers, and dish cards shown with unrelated replies. LLM is faked."""
from types import SimpleNamespace

from langchain_core.messages import HumanMessage

from app.llm.graph import build_graph
from app.llm.models import ChatReply, UserInputAnalysis
from app.llm.nodes.user_input_node import cards_to_show
from app.llm.routes import route_after_user_input
from app.schemas.chat_schema import SavedPreferences

MENU = [
    {"name": "Chocolate Brownie", "price": "149.00", "allergens": ["gluten", "milk", "egg"], "is_available": True,
     "description": "Dense chocolate brownie.", "category": "Desserts", "diet_label": "egg", "inferred_fields": []},
    {"name": "Creamy Alfredo Pasta", "price": "269.00", "allergens": ["gluten", "milk"], "is_available": True,
     "description": "Penne in a parmesan cream sauce.", "category": "Pasta", "diet_label": "veg",
     "inferred_fields": []},
]
FOUND = [{"id": 1, "name": "Peri Peri Fries"}, {"id": 2, "name": "Vanilla Scoop"}]


class _Bot:
    def __init__(self, analysis, reply="Happy to help!"):
        self.analysis, self.reply, self.prompts, self.replies = analysis, reply, [], 0
        self.graph = build_graph(self, lambda **kw: [dict(i) for i in FOUND])

    def with_structured_output(self, schema):
        if schema is ChatReply:
            return SimpleNamespace(invoke=self._reply)
        return SimpleNamespace(invoke=self._analyse)

    def _analyse(self, messages):
        self.prompts.append(messages[0].content)
        return self.analysis

    def _reply(self, messages):
        self.replies += 1
        return ChatReply(reply=self.reply)

    def ask(self, query, cart=()):
        return self.graph.invoke(
            {"user_query": query, "messages": [HumanMessage(content=query)], "cafe_menu": MENU, "retrieved_items": [],
             "cafe_id": "CAFE001", "cart_lines": [{"name": n, "allergens": []} for n in cart]},
            config={"configurable": {"thread_id": "t"}},
        )


def test_a_price_question_the_model_missed_is_still_answered_from_the_menu():
    bot = _Bot(UserInputAnalysis(intent="menu_question", asked_dishes=["brownie"]))
    result = bot.ask("how much is the brownie?")
    assert result["response"] == "Chocolate Brownie is ₹149." and bot.replies == 0


def test_the_cart_is_given_to_the_model_so_it_can_resolve_it():
    bot = _Bot(UserInputAnalysis(intent="menu_question", asks_details=True, asked_dishes=["Creamy Alfredo Pasta"]))
    result = bot.ask("does it have cheese?", cart=["Creamy Alfredo Pasta"])
    assert "Items in the customer's cart" in bot.prompts[0] and "- Creamy Alfredo Pasta" in bot.prompts[0]
    assert "parmesan cream sauce" in result["response"] and "allergic" not in result["response"]


def test_unclear_messages_get_a_model_reply_instead_of_a_canned_one():
    assert route_after_user_input({"intent": "unclear"}) == "respond"
    bot = _Bot(UserInputAnalysis(intent="unclear"), reply="Do you mean the bread in a dish, or a side?")
    assert bot.ask("hmm bread")["response"] == "Do you mean the bread in a dish, or a side?"


def test_dish_cards_only_go_with_suggestions_or_dishes_the_reply_names():
    assert cards_to_show("recommendation", False, FOUND, "Here you go") == FOUND
    assert cards_to_show("menu_question", True, FOUND, "Cheaper ones") == FOUND
    assert cards_to_show("menu_question", False, FOUND, "Prices are as listed on the menu.") == []
    assert cards_to_show("menu_question", False, FOUND, "Try the Vanilla Scoop!") == [FOUND[1]]


def test_a_reply_without_cards_keeps_the_earlier_numbered_list():
    bot = _Bot(UserInputAnalysis(intent="recommendation"), reply="Here are some ideas.")
    bot.ask("something light")
    bot.analysis, bot.reply = UserInputAnalysis(intent="menu_question"), "I can't offer discounts, sorry."
    result = bot.ask("any discount?")
    assert result["retrieved_items"] == [] and [d["name"] for d in result["last_suggested"]] == ["Peri Peri Fries", "Vanilla Scoop"]


def test_saved_preferences_are_returned_in_the_backend_vocabulary():
    prefs = SavedPreferences.from_state({"dietary_preference": "veg", "allergens": ["gluten"], "allergens_asked": True})
    assert prefs.model_dump() == {"dietary_preference": "veg", "allergens": ["gluten"], "allergens_asked": True}
    assert SavedPreferences.from_state({}).dietary_preference == "no_preference"


def test_a_discount_request_gets_no_menu_search_or_cards():
    bot = _Bot(UserInputAnalysis(intent="recommendation"), reply="Prices are as listed on the menu.")
    result = bot.ask("okay. can i get any discount on the pasta?")
    assert result["intent"] == "general_question" and result["retrieved_items"] == []
    # "gluten-free" is not a request for something free.
    bot.ask("anything gluten-free?")
    assert bot.graph.get_state({"configurable": {"thread_id": "t"}}).values["intent"] == "recommendation"


def test_an_ingredient_question_names_the_listed_allergen():
    bot = _Bot(UserInputAnalysis(intent="menu_question", asks_allergens=True, asked_dishes=["alfredo"],
                                 asked_allergens=["cheese"]))
    reply = bot.ask("does the alfredo have cheese?")["response"]
    assert "That includes milk (cheese)" in reply
