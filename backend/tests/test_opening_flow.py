"""Today's specials and asking about diet before dishes are shown. LLM and database are faked."""
from datetime import date, timedelta
from types import SimpleNamespace

from langchain_core.messages import HumanMessage

from app.llm.graph import build_graph
from app.llm.models import ChatReply, UserInputAnalysis
from app.llm.nodes import user_input_node
from app.services.specials_service import pick_specials

PIZZAS = [
    {"id": 1, "name": "Margherita", "diet_label": "veg"},
    {"id": 2, "name": "Chicken Pizza", "diet_label": "non_veg"},
]
MENU = [{"id": i, "category": f"C{i % 6}"} for i in range(30)]


class _Bot:
    def __init__(self, found=PIZZAS):
        self.searches, self.prompts = [], []
        self.found, self.reply, self.analysis = found, "Veg or non-veg?", None
        self.graph = build_graph(self, self._retrieve)

    def with_structured_output(self, schema):
        if schema is ChatReply:
            return SimpleNamespace(invoke=self._reply)
        return SimpleNamespace(invoke=lambda messages: self.analysis)

    def _reply(self, messages):
        self.prompts.append(messages[-1].content)
        return ChatReply(reply=self.reply)

    def _retrieve(self, **kwargs):
        self.searches.append((kwargs["query"], kwargs["dietary_preference"], kwargs["allergens"]))
        return [dict(i) for i in self.found]

    def ask(self, text, options=None, **analysis):
        self.analysis = UserInputAnalysis(**analysis)
        return self.graph.invoke(
            {"user_query": text, "messages": [HumanMessage(content=text)], "cafe_menu": [], "cafe_id": "CAFE001",
             "selected_options": options},
            config={"configurable": {"thread_id": "t", "db": None}},
        )


def test_specials_stay_the_same_all_day_and_change_the_next():
    today = date(2026, 12, 14)
    picked = pick_specials(MENU, today, 4)
    assert picked == pick_specials(list(reversed(MENU)), today, 4)
    assert len({i["category"] for i in picked}) == 4
    assert any(pick_specials(MENU, today + timedelta(days=d), 4) != picked for d in (1, 2))


def test_small_menus_still_fill_the_specials():
    menu = [{"id": i, "category": "Tea"} for i in range(3)]
    assert len(pick_specials(menu, date(2026, 12, 14), 4)) == 3


def test_diet_is_asked_before_any_dish_and_the_answer_brings_the_dishes():
    bot = _Bot()
    asked = bot.ask("show me your best pizza", intent="recommendation")
    assert asked["options"]["key"] == "dietary" and asked["retrieved_items"] == []
    assert "Margherita" not in bot.prompts[0]

    bot.reply = "Here you go!"
    answered = bot.ask("Vegetarian", options={"dietary": "veg"}, intent="preference_only", dietary_preference="veg")
    assert bot.searches[-1] == ("show me your best pizza", "veg", [])
    assert len(answered["retrieved_items"]) == 2 and answered["options"] is None


def test_a_typed_answer_also_brings_the_dishes_but_a_new_topic_does_not():
    bot = _Bot()
    bot.ask("best pizza", intent="recommendation")
    bot.ask("either is fine", intent="unclear")
    assert bot.searches[-1][0] == "best pizza" and len(bot.searches) == 2

    other = _Bot()
    other.ask("best pizza", intent="recommendation")
    other.ask("thanks, hi", intent="greeting")
    other.ask("hmm", intent="unclear")
    assert len(other.searches) == 1


def test_the_search_still_waits_while_an_allergy_is_unnamed():
    bot = _Bot()
    bot.ask("best pizza", intent="recommendation")
    bot.ask("veg but I have allergies", intent="preference_only", dietary_preference="veg", allergies_unnamed=True)
    assert len(bot.searches) == 1
    bot.ask("Allergies: Soy", options={"allergens": ["soy"]}, intent="preference_only", allergens=["soy"])
    assert bot.searches[-1] == ("best pizza", "veg", ["soy"])


def test_diet_is_not_asked_when_the_dishes_are_all_alike_or_asked_before():
    bot = _Bot(found=[PIZZAS[0]])
    assert bot.ask("pizza", intent="recommendation")["options"] is None
    bot = _Bot()
    bot.ask("pizza", intent="recommendation")
    bot.ask("hello", intent="greeting")
    again = bot.ask("pizza", intent="recommendation")
    assert again["options"] is None and len(again["retrieved_items"]) == 2


def test_asking_for_the_specials_shows_the_days_dishes(monkeypatch):
    monkeypatch.setattr(user_input_node, "todays_specials", lambda *a: [dict(i) for i in PIZZAS])
    bot = _Bot()
    result = bot.ask("what are today's specials?", intent="menu_question")
    assert bot.searches == [] and [i["id"] for i in result["retrieved_items"]] == [1, 2]
    assert result["options"] is None and "today's specials" in bot.prompts[0]
