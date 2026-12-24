"""The bot's reply must not invent dishes, state prices or promise allergy safety. LLM is faked."""
from types import SimpleNamespace

import pytest

from app.core import guardrails
from app.llm.models import ChatReply
from app.llm.nodes.user_input_node import build_response_generation_node

MENU = [
    {"name": "Brownie", "is_available": True},
    {"name": "Nut-Free Cookie", "is_available": True},
    {"name": "Cheesecake", "is_available": True},
    {"name": "Cold Coffee", "is_available": False},
]
RETRIEVED = [{"name": "Brownie", "price": 150.0}, {"name": "Nut-Free Cookie", "price": 90.0}]


class _LLM:
    """Hands out the queued replies in order and records every prompt."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def with_structured_output(self, schema):
        assert schema is ChatReply
        return SimpleNamespace(invoke=self._invoke)

    def _invoke(self, messages):
        self.prompts.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def _reply(text, *dishes):
    return ChatReply(reply=text, mentioned_dishes=list(dishes))


def _run(llm, query="something sweet", **state):
    node = build_response_generation_node(llm)
    return node({"user_query": query, "intent": "recommendation", "cafe_name": "Juniper",
                 "retrieved_items": RETRIEVED, "cafe_menu": MENU, **state})


GOOD = _reply("The Brownie is lovely today!", "Brownie")

BAD = {
    "invented dish": _reply("Try our Truffle Waffle!", "Truffle Waffle"),
    "invented dish left out of the list": _reply("Try our Truffle Waffle!"),
    "invented dish in lower case, left out": _reply("Our tiramisu is lovely today."),
    "menu dish by part of its name": _reply("Our cheesecakes are a hit."),
    "invented name without a food word": _reply("The Dragon Fire Bowl is great."),
    "invented after declining another": _reply("We don't have sushi, but our ramen is great."),
    "menu dish that was not retrieved": _reply("Try the Cheesecake!"),
    "unavailable dish nobody asked about": _reply("A Cold Coffee would go nicely."),
    "wrong price": _reply("The Brownie is just ₹99.", "Brownie"),
    "correct price": _reply("The Brownie is Rs. 150.", "Brownie"),
    "price in words": _reply("The Brownie costs 150.", "Brownie"),
    "allergy guarantee": _reply("The Brownie is nut-free.", "Brownie"),
    "safe for you": _reply("The Brownie is totally safe for you.", "Brownie"),
    "allergen free": _reply("That one is allergen free!"),
    "kitchen promise": _reply("Our veg dishes can be prepared without nuts, but please check with the staff."),
    "leaving an allergen out": _reply("We can leave out the nuts for you."),
    "does not contain": _reply("The Brownie doesn’t contain any milk.", "Brownie"),
    "no nuts": _reply("The Brownie contains no nuts.", "Brownie"),
}


@pytest.mark.parametrize("bad", BAD.values(), ids=BAD.keys())
def test_a_bad_reply_is_retried_and_then_replaced(bad):
    llm = _LLM(bad, bad)
    result = _run(llm)

    assert len(llm.prompts) == 2
    assert result["response"] != bad.reply
    assert "Brownie" in result["response"] and "₹" not in result["response"]
    # Rejected text must not enter conversation memory: only the follow-up step records the final reply.
    assert "messages" not in result


def test_good_reply_passes_with_one_call():
    llm = _LLM(GOOD)
    assert _run(llm)["response"] == GOOD.reply and len(llm.prompts) == 1


def test_second_attempt_is_used_when_it_is_clean():
    llm = _LLM(BAD["wrong price"], GOOD)
    assert _run(llm)["response"] == GOOD.reply
    assert "price" in llm.prompts[1][-1].content


@pytest.mark.parametrize("reply, query", [
    (_reply("The Nut-Free Cookie is a nice pick.", "Nut-Free Cookie"), "cookie?"),
    (_reply("Both of these come in under ₹200.", "Brownie"), "anything under ₹200?"),
    (_reply("Our sugar-free options are limited, but the Brownie is great.", "Brownie"), "sweet"),
])
def test_dish_names_and_the_customers_own_budget_are_allowed(reply, query):
    assert _run(_LLM(reply), query=query)["response"] == reply.reply


def test_echoed_amount_that_is_not_a_budget_is_rejected():
    reply = _reply("Yes, the Brownie is ₹100.", "Brownie")
    assert _run(_LLM(reply, reply), query="is the brownie ₹100?")["response"] != reply.reply


def test_asking_about_an_unavailable_dish_says_so():
    reply = _reply("Sorry, the Cold Coffee is off today.")
    llm = _LLM(reply)
    assert "currently unavailable" in _run(llm, query="can I get a cold coffee?")["response"]
    assert len(llm.prompts) == 1


def test_fallback_without_dishes_and_with_an_allergy():
    bad = BAD["invented dish"]
    empty = _run(_LLM(bad, bad), retrieved_items=[])["response"]
    assert "Truffle" not in empty and empty

    allergic = _run(_LLM(bad, bad), allergens=["peanuts"])["response"]
    assert "staff" in allergic


def test_unreadable_model_output_falls_back_but_outages_still_raise():
    llm = _LLM(ValueError("not valid JSON"), ValueError("not valid JSON"))
    assert "Brownie" in _run(llm)["response"]

    with pytest.raises(RuntimeError):
        _run(_LLM(RuntimeError("all models down")))


def test_cafe_name_is_not_mistaken_for_a_dish():
    menu = MENU + [{"name": "Juniper", "is_available": True}]
    reply = _reply("Welcome to Juniper Cafe!")
    assert guardrails.find_reply_problem(reply.reply, [], [], menu, "hi", cafe_name="Juniper Cafe") is None


def test_a_preference_update_is_not_told_that_nothing_matched():
    llm = _LLM(_reply("Got it, no allergies!"))
    _run(llm, query="actually I have no allergies", intent="preference_only", retrieved_items=[])
    prompt = llm.prompts[0][-1].content
    assert "No menu search was run" in prompt and "[]" not in prompt


@pytest.mark.parametrize("text, query", [
    ("Sorry, we don't have sushi. The Brownie is worth a try!", "do you have sushi?"),
    ("Hey there! Welcome in! What are you in the mood for?", "hi"),
    ("Happy Diwali! The Brownie would be a sweet treat.", "something sweet"),
])
def test_ordinary_replies_are_not_mistaken_for_invented_dishes(text, query):
    assert _run(_LLM(_reply(text)), query=query)["response"] == text


def test_customer_asking_for_a_missing_dish_does_not_make_it_available():
    bad = _reply("Yes, our sushi is fresh today!")
    assert "sushi" not in _run(_LLM(bad, bad), query="do you have sushi?")["response"]


@pytest.mark.parametrize("category, text", [
    ("Vegetarian Curries", "Our veg curry is a good pick."),
    ("Pastries", "A pastry would go well with that."),
    ("Brownies", "Our brownies are lovely."),
    ("Sandwiches & Wraps", "A sandwich would be filling."),
    ("Peri Peri Fries", "The fries are crunchy."),
])
def test_singular_and_plural_forms_match(category, text):
    menu = [{"name": "House Special", "category": category}]
    assert guardrails.find_reply_problem(text, [], menu, menu, "something nice") is None
    other = [{"name": "House Special", "category": "Salads"}]
    assert guardrails.find_reply_problem(text, [], other, other, "something nice")
