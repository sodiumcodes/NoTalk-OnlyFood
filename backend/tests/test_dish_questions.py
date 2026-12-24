"""Price and allergen questions are answered from menu data, never by the model. LLM is faked."""
from types import SimpleNamespace

import pytest
from langchain_core.messages import HumanMessage

from app.llm.graph import build_graph
from app.llm.models import ChatReply, UserInputAnalysis

MENU = [
    {"name": "Walnut Brownie", "price": "150.00", "allergens": ["tree nuts", "egg"], "is_available": True,
     "description": "Warm chocolate brownie with walnuts", "category": "Dessert", "diet_label": "egg",
     "inferred_fields": ["diet_label"]},
    {"name": "Choco Brownie", "price": "129.50", "allergens": None, "is_available": True},
    {"name": "Masala Dosa", "price": "90.00", "allergens": None, "is_available": True,
     "description": "Crisp dosa with spiced potato.", "category": "Tiffin", "diet_label": "unclear",
     "inferred_fields": []},
    {"name": "Cold Coffee", "price": "120.00", "allergens": ["milk"], "is_available": False},
]


class _LLM:
    def __init__(self):
        self.analysis = None
        self.reply_calls = 0

    def with_structured_output(self, schema):
        if schema is ChatReply:
            return SimpleNamespace(invoke=self._reply)
        return SimpleNamespace(invoke=lambda messages: self.analysis)

    def _reply(self, messages):
        self.reply_calls += 1
        return ChatReply(reply="Happy to help!")


class _Bot:
    def __init__(self):
        self.llm = _LLM()
        self.retrievals = 0
        self.graph = build_graph(self.llm, self._retrieve)

    def _retrieve(self, *args, **kwargs):
        self.retrievals += 1
        return []

    def ask(self, query, **analysis):
        self.llm.analysis = UserInputAnalysis(**{"intent": "menu_question", **analysis})
        return self.graph.invoke(
            {"user_query": query, "messages": [HumanMessage(content=query)], "cafe_menu": MENU, "retrieved_items": [],
             "cafe_name": "Juniper"},
            config={"configurable": {"thread_id": "t"}},
        )["response"]


def test_price_comes_from_the_menu_without_calling_the_reply_model():
    bot = _Bot()
    reply = bot.ask("how much is the walnut brownie?", asks_price=True, asked_dishes=["walnut brownie"])
    assert reply == "Walnut Brownie is ₹150."
    assert bot.llm.reply_calls == 0 and bot.retrievals == 0


def test_a_short_name_lists_every_matching_dish():
    reply = _Bot().ask("how much are the brownies?", asks_price=True, asked_dishes=["brownies"])
    assert "Walnut Brownie is ₹150." in reply and "Choco Brownie is ₹129.50." in reply


def test_a_full_name_in_the_question_is_found_even_if_the_model_misses_it():
    assert _Bot().ask("price of masala dosa", asks_price=True) == "Masala Dosa is ₹90."


def test_blank_allergens_means_confirm_with_staff():
    reply = _Bot().ask("allergens in masala dosa?", asks_allergens=True, asked_dishes=["masala dosa"])
    assert "doesn't specify allergens for Masala Dosa" in reply and "confirm with our staff" in reply


def test_listed_allergens_are_mentioned():
    reply = _Bot().ask("does the walnut brownie have nuts?", asks_allergens=True,
                       asked_dishes=["walnut brownie"], asked_allergens=["nuts"])
    assert "lists these allergens: tree nuts, egg." in reply
    assert "includes tree nuts (nuts)" in reply and "staff" not in reply


def test_an_allergen_that_is_not_listed_is_referred_to_staff():
    reply = _Bot().ask("sesame in the walnut brownie?", asks_allergens=True,
                       asked_dishes=["walnut brownie"], asked_allergens=["sesame"])
    assert "tree nuts, egg" in reply and "For sesame, please confirm with our staff." in reply


def test_an_allergy_declared_earlier_is_checked_too():
    bot = _Bot()
    bot.ask("I am allergic to soy", intent="preference_only", allergens=["soy"])
    reply = bot.ask("is the walnut brownie ok?", asks_allergens=True, asked_dishes=["walnut brownie"])
    assert "For soy, please confirm with our staff." in reply


def test_unknown_and_unavailable_dishes():
    bot = _Bot()
    assert "couldn't find" in bot.ask("how much is the waffle?", asks_price=True, asked_dishes=["waffle"])
    gone = bot.ask("how much is cold coffee?", asks_price=True, asked_dishes=["cold coffee"])
    assert gone == "Sorry, Cold Coffee is currently unavailable." and "120" not in gone

    mixed = bot.ask("price of cold coffee and masala dosa", asks_price=True,
                    asked_dishes=["cold coffee", "masala dosa"])
    assert "Masala Dosa is ₹90." in mixed and "Cold Coffee" not in mixed and "isn't available" in mixed


def test_questions_without_a_named_dish_use_the_normal_flow():
    bot = _Bot()
    bot.ask("how much is the walnut brownie?", asks_price=True, asked_dishes=["walnut brownie"])
    # The previous question must not carry over to this turn.
    assert bot.ask("what desserts do you have?", intent="recommendation") == "Happy to help!"
    assert bot.retrievals == 1


def test_dish_details_come_from_its_menu_fields():
    bot = _Bot()
    # A declared nut allergy must not stop the bot answering about a dish with nuts.
    bot.ask("I am allergic to nuts", intent="preference_only", allergens=["nuts"])
    reply = bot.ask("what is in the walnut brownie?", asks_details=True, asked_dishes=["walnut brownie"])
    assert "Warm chocolate brownie with walnuts." in reply and "Dessert" in reply
    assert "contains egg" in reply and "based on the menu description" in reply
    assert "tree nuts, egg" in reply and "includes tree nuts" in reply and "confirm" in reply


def test_unconfirmed_diet_and_blank_allergens_are_referred_to_staff():
    reply = _Bot().ask("is the masala dosa veg?", asks_details=True, asked_dishes=["masala dosa"])
    assert "doesn't confirm whether it's veg" in reply
    assert "doesn't specify allergens" in reply


def test_an_ambiguous_detail_question_asks_which_dish():
    reply = _Bot().ask("tell me about the brownie", asks_details=True, asked_dishes=["brownie"])
    assert "Walnut Brownie" in reply and "Choco Brownie" in reply and "Which" in reply
    assert "Warm chocolate" not in reply


def test_unavailable_dish_gets_no_details():
    reply = _Bot().ask("what is in cold coffee?", asks_details=True, asked_dishes=["cold coffee"])
    assert reply == "Sorry, Cold Coffee is currently unavailable."


def test_a_detail_question_about_nothing_on_the_menu_uses_the_normal_flow():
    bot = _Bot()
    assert bot.ask("tell me about your sushi", asks_details=True, asked_dishes=["sushi"]) == "Happy to help!"
    assert bot.retrievals == 1


def test_asking_to_leave_an_allergen_out_is_referred_to_staff():
    reply = _Bot().ask("can you make the brownie without egg?", asks_allergens=True, asks_details=True,
                       asked_dishes=["brownie"], asked_allergens=["egg"])
    assert "can't say whether the kitchen can leave that out" in reply
    assert "Which one would you like to hear about" not in reply
