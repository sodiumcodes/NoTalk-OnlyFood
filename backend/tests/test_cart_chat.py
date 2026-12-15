"""Cart changes by chat go through the cart service. LLM and cart storage are faked."""
import ast
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain_core.messages import HumanMessage

from app.core.config import settings
from app.errors.cart_error import StaleCartError
from app.llm.graph import build_graph
from app.llm.models import CartAction, ChatReply, UserInputAnalysis
from app.llm.nodes import cart_node
from app.schemas.cart_schema import CartLineResponse, CartResponse, UnavailableCartLine

MENU = [
    {"id": 1, "name": "Walnut Brownie", "price": "150.00", "is_available": True, "allergens": ["tree nuts"]},
    {"id": 2, "name": "Choco Brownie", "price": "130.00", "is_available": True, "allergens": None},
    {"id": 3, "name": "Masala Dosa", "price": "90.00", "is_available": True, "allergens": None},
    {"id": 4, "name": "Cold Coffee", "price": "120.00", "is_available": False, "allergens": ["milk"]},
]


class _Cart:
    """Stands in for cart_service, with the same version rule."""

    def __init__(self):
        self.lines, self.gone, self.version, self.stale = {}, [], 1, 0

    def get_cart(self, db, sid):
        lines = []
        for item_id, (qty, note) in self.lines.items():
            item = MENU[item_id - 1]
            price = Decimal(item["price"])
            lines.append(CartLineResponse(item_id=item_id, name=item["name"], quantity=qty, unit_price=price,
                                          line_total=price * qty, special_request=note))
        return CartResponse(session_id=sid, version=self.version, lines=lines, unavailable_lines=self.gone,
                            total=sum((l.line_total for l in lines), Decimal("0")))

    def cart_snapshot(self, db, sid, cafe_id=None):
        return self.get_cart(db, sid)

    def _check(self, sid, expected):
        if self.stale:
            self.stale -= 1
            self.version += 1
        if expected != self.version:
            raise StaleCartError(self.get_cart(None, sid))
        self.version += 1

    def add_item(self, db, sid, item_id, quantity, special_request, expected_version):
        self._check(sid, expected_version)
        qty, note = self.lines.get(item_id, (0, None))
        self.lines[item_id] = (qty + quantity, special_request or note)
        return self.get_cart(db, sid)

    def update_item(self, db, sid, item_id, quantity, special_request, expected_version):
        self._check(sid, expected_version)
        if quantity == 0:
            self.lines.pop(item_id, None)
            self.gone = [g for g in self.gone if g.item_id != item_id]
        else:
            qty, note = self.lines[item_id]
            self.lines[item_id] = (quantity or qty, note if special_request is None else special_request or None)
        return self.get_cart(db, sid)


class _Bot:
    def __init__(self, cart):
        self.cart, self.analysis, self.reply_calls, self.prompts = cart, None, 0, []
        self.graph = build_graph(self, lambda *a, **k: [])
        self.config = {"configurable": {"thread_id": str(uuid4()), "db": object()}}

    def with_structured_output(self, schema):
        if schema is ChatReply:
            return SimpleNamespace(invoke=self._reply)
        return SimpleNamespace(invoke=lambda messages: self.analysis)

    def _reply(self, messages):
        self.reply_calls += 1
        self.prompts.append(messages[-1].content)
        return ChatReply(reply="Happy to help!")

    def ask(self, *actions, query="q", **analysis):
        self.analysis = UserInputAnalysis(**{
            "intent": "cart_action", "cart_actions": [CartAction(**a) for a in actions], **analysis})
        return self.graph.invoke(
            {"user_query": query, "messages": [HumanMessage(content=query)], "cafe_menu": MENU,
             "retrieved_items": [], "cafe_info": {"wifi": True}},
            config=self.config,
        )["response"]

    def say(self, text, **analysis):
        return self.ask(query=text, **analysis)


@pytest.fixture
def cart(monkeypatch):
    fake = _Cart()
    for name in ("get_cart", "cart_snapshot", "add_item", "update_item"):
        monkeypatch.setattr(cart_node.cart_service, name, getattr(fake, name))
    return fake


@pytest.fixture
def bot(cart):
    return _Bot(cart)


def add(dish, **extra):
    return {"action": "add", "dish": dish, **extra}


def test_add_without_a_quantity_adds_one_and_says_so(bot, cart):
    reply = bot.ask(add("masala dosa"))
    assert cart.lines == {3: (1, None)}
    assert "added 1 × Masala Dosa" in reply and "more" in reply and bot.reply_calls == 0


def test_add_with_quantity_and_note(bot, cart):
    reply = bot.ask(add("Masala Dosa", quantity=2, note="less spicy"))
    assert cart.lines == {3: (2, "less spicy")}
    assert "2 × Masala Dosa" in reply and "less spicy" in reply and "can't promise" in reply


def test_an_ambiguous_name_asks_and_changes_nothing(bot, cart):
    reply = bot.ask(add("brownie"))
    assert not cart.lines and "Walnut Brownie or Choco Brownie" in reply


def test_unknown_and_unavailable_dishes_are_not_added(bot, cart):
    assert "couldn't find" in bot.ask(add("waffle"))
    reply = bot.ask(add("cold coffee"), add("masala dosa"))
    assert "isn't available" in reply and "Cold Coffee" not in reply and "1 × Masala Dosa" in reply
    assert list(cart.lines) == [3]


def test_quantity_limit_is_explained(bot, cart):
    limit = settings.CART_MAX_QUANTITY
    assert str(limit) in bot.ask(add("masala dosa", quantity=limit + 1))
    bot.ask(add("masala dosa", quantity=limit))
    assert str(limit) in bot.ask(add("masala dosa"))
    assert str(limit) in bot.ask({"action": "set_quantity", "dish": "masala dosa", "quantity": 99})
    assert cart.lines[3][0] == limit


def test_change_quantity_note_and_remove(bot, cart):
    bot.ask(add("masala dosa"), add("walnut brownie"))
    assert "now 3" in bot.ask({"action": "set_quantity", "dish": "dosa", "quantity": 3})
    assert "can't promise" in bot.ask({"action": "set_note", "dish": "dosa", "note": "no onion"})
    assert cart.lines[3] == (3, "no onion")
    bot.ask({"action": "remove", "dish": "dosa", "quantity": 1})
    assert cart.lines[3][0] == 2
    assert "Removed Masala Dosa" in bot.ask({"action": "remove", "dish": "dosa"})
    assert list(cart.lines) == [1]


def test_changes_to_a_dish_not_in_the_cart(bot, cart):
    assert "isn't in your cart" in bot.ask({"action": "remove", "dish": "masala dosa"})
    reply = bot.ask({"action": "set_note", "dish": "masala dosa", "note": "no onion"})
    assert "add it" in reply and not cart.lines


def test_removing_matches_against_the_cart(bot, cart):
    bot.ask(add("walnut brownie"))
    # "brownie" is ambiguous on the menu but not in this cart.
    bot.ask({"action": "remove", "dish": "brownie"})
    assert not cart.lines


def test_a_sold_out_line_can_be_removed_without_naming_it(bot, cart):
    cart.gone = [UnavailableCartLine(item_id=4, name="Cold Coffee")]
    assert "no longer available" in bot.ask({"action": "review"})
    reply = bot.ask({"action": "remove", "dish": "cold coffee"})
    assert not cart.gone and "Cold Coffee" not in reply


def test_review_uses_the_service_totals_and_points_to_confirm(bot, cart):
    assert "empty" in bot.ask({"action": "review"})
    bot.ask(add("masala dosa", quantity=2))
    reply = bot.ask({"action": "review"}, query="place my order")
    assert "2 × Masala Dosa (₹180)" in reply and "Total: ₹180" in reply and "Confirm" in reply


def test_a_stale_version_is_retried_once(bot, cart):
    cart.stale = 1
    assert "added" in bot.ask(add("masala dosa")) and cart.lines
    cart.stale = 2
    assert "changed" in bot.ask(add("walnut brownie")) and list(cart.lines) == [3]


def test_unnamed_allergies_are_asked_about_before_adding(bot, cart):
    reply = bot.ask(add("masala dosa"), allergies_unnamed=True)
    assert "which allergens" in reply and not cart.lines


def test_a_dish_matching_a_declared_allergy_is_added(bot, cart):
    # The follow-up step appends the cart's allergy warning.
    bot.ask(add("walnut brownie"), allergens=["nuts"])
    assert list(cart.lines) == [1]


def test_actions_are_ignored_unless_the_message_is_a_cart_request(bot, cart):
    bot.ask(add("masala dosa"), intent="recommendation")
    assert not cart.lines


def test_a_cart_message_with_no_action_changes_nothing(bot, cart):
    assert "dish" in bot.ask() and not cart.lines


def test_a_question_in_the_same_message_is_answered_too(bot, cart):
    reply = bot.ask(add("masala dosa"), cafe_topics=["wifi"])
    assert "Masala Dosa" in reply and "Wi-Fi" in reply


def test_the_cart_node_cannot_place_orders():
    tree = ast.parse(Path(cart_node.__file__).read_text(encoding="utf-8"))
    imported = {
        f"{getattr(n, 'module', '')}.{a.name}"
        for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names
    }
    assert not any("order" in name.lower() for name in imported)


def test_okay_after_a_special_request_points_to_the_staff_once(bot, cart):
    cart.lines = {3: (1, None)}
    bot.ask({"action": "set_note", "dish": "dosa", "note": "less spicy"})
    bot.say("okay", intent="greeting")
    assert 'special request "less spicy"' in bot.prompts[-1] and "apologise" in bot.prompts[-1]
    bot.say("okay", intent="greeting")
    assert "special request" not in bot.prompts[-1] and "Customer intent: small_talk" in bot.prompts[-1]


def test_a_note_that_was_not_saved_is_not_followed_up(bot, cart):
    bot.ask({"action": "set_note", "dish": "dosa", "note": "less spicy"})
    bot.say("okay", intent="greeting")
    assert "special request" not in bot.prompts[-1]
