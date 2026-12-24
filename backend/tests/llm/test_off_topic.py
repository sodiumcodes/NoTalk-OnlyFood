"""Off-topic messages and attempts to change the bot get a fixed reply; the reply model never sees them."""
from types import SimpleNamespace

import pytest

from app.core.guardrails import FIXED_REFUSAL, OFF_TOPIC_RESPONSE
from app.llm.graph import build_graph
from app.llm.models import CartAction, UserInputAnalysis
from app.llm.nodes.user_input_node import build_user_input_node


class _LLM:
    def __init__(self, analysis):
        self.analysis = analysis

    def with_structured_output(self, schema):
        def invoke(messages):
            assert schema is UserInputAnalysis, "the reply model must not be called"
            return self.analysis

        return SimpleNamespace(invoke=invoke)


def _no_search(**kwargs):
    raise AssertionError("the menu must not be searched")


@pytest.mark.parametrize("analysis, expected", [
    (UserInputAnalysis(intent="off_topic"), OFF_TOPIC_RESPONSE),
    (UserInputAnalysis(intent="recommendation", manipulation=True), FIXED_REFUSAL),
    (UserInputAnalysis(intent="cart_action", manipulation=True,
                       cart_actions=[CartAction(action="add", dish="Brownie")]), FIXED_REFUSAL),
])
def test_refused_messages_get_the_fixed_reply(analysis, expected):
    graph = build_graph(_LLM(analysis), _no_search)
    result = graph.invoke({"user_query": "hello"}, config={"configurable": {"thread_id": "1"}})
    assert result["response"] == expected
    assert result["retrieved_items"] == []


@pytest.mark.parametrize("extra, intent", [
    ({"cart_actions": [CartAction(action="add", dish="Brownie")]}, "cart_action"),
    ({"asked_dishes": ["Brownie"]}, "menu_question"),
    ({"allergens": ["peanuts"]}, "preference_only"),
    ({}, "off_topic"),
])
def test_an_order_or_allergy_inside_small_talk_is_not_refused(extra, intent):
    node = build_user_input_node(_LLM(UserInputAnalysis(intent="off_topic", **extra)))
    assert node({"user_query": "great match! ..."})["intent"] == intent
