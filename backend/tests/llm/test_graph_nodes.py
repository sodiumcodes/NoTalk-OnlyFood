"""Tests for preference merging and follow-up questions inside the graph."""
from unittest.mock import MagicMock
from app.llm.models import UserInputAnalysis
from app.llm.nodes.user_input_node import add_follow_ups, apply_preferences, build_user_input_node


def test_apply_preferences_sets_asked_flags():
    updates = apply_preferences({}, dietary="Non-Veg", allergens=["Dairy"])
    assert updates == {"dietary_preference": "non_veg", "dietary_asked": True, "allergens": ["milk"], "allergens_asked": True}


def test_apply_preferences_none_means_not_mentioned():
    assert apply_preferences({"allergens": ["milk"]}, dietary=None, allergens=None) == {}


def test_apply_preferences_merges_and_clears_allergens():
    assert apply_preferences({"allergens": ["milk"]}, allergens=["peanuts"])["allergens"] == ["milk", "peanuts"]
    assert apply_preferences({"allergens": ["milk"]}, allergens="none")["allergens"] == []
    assert apply_preferences({"allergens": ["milk"]}, allergens=[])["allergens"] == []


def test_user_input_node_applies_buttons_then_text_and_resets_turn_outputs():
    llm = MagicMock()
    llm.with_structured_output.return_value.invoke.return_value = UserInputAnalysis(
        intent="recommendation", allergens=["peanuts"]
    )
    node = build_user_input_node(llm)
    out = node({
        "user_query": "something sweet, no peanuts",
        "selected_options": {"dietary": "veg"},
        "retrieved_items": [{"id": 1}],
        "options": {"key": "dietary"},
    })
    assert out["intent"] == "recommendation"
    assert out["dietary_preference"] == "veg" and out["dietary_asked"] is True
    assert out["allergens"] == ["peanuts"] and out["allergens_asked"] is True
    # Last turn's suggestions and buttons are not carried over.
    assert out["retrieved_items"] == [] and out["options"] is None


def test_every_added_dish_shows_its_allergens_and_the_allergy_options():
    state = {
        "response": "Added!", "options": None, "allergens_asked": True, "added_dishes": ["Tea", "Water"],
        "cart_lines": [{"name": "Tea", "allergens": ["milk"]}, {"name": "Water", "allergens": None}],
        "cafe_menu": [{"name": "Tea", "allergens": ["milk"]}, {"name": "Water", "allergens": None}],
    }
    out = add_follow_ups(state)
    assert out["options"]["key"] == "allergens"
    assert "Allergens listed in the menu for Tea: milk." in out["response"]
    # Blank means not specified, never allergen-free.
    assert "No allergens are listed in the menu for Water, so please check with our staff." in out["response"]

    # A message that adds nothing does not bring the question up again.
    assert add_follow_ups({**state, "added_dishes": []})["options"] is None


def test_tapped_allergens_are_the_complete_list():
    state = {"allergens": ["milk", "soy"]}
    assert apply_preferences(state, allergens=["soy"], replace_allergens=True)["allergens"] == ["soy"]


def test_follow_up_does_not_stack_on_another_question():
    out = add_follow_ups({"response": "Veg or non-veg?", "options": {"key": "dietary"}, "added_dishes": ["Tea"], "cart_lines": [{"name": "Tea", "allergens": []}]})
    assert out["options"]["key"] == "dietary" and "allergens_asked" not in out


def test_follow_up_warns_about_cart_conflicts_with_aliases():
    out = add_follow_ups({
        "response": "Sure.",
        "intent": "cart_action",
        "allergens": ["milk"],
        "allergens_asked": True,
        "cart_lines": [{"name": "Paneer Tikka", "allergens": ["dairy"]}, {"name": "Lemon Soda", "allergens": []}],
    })
    assert "contains an ingredient you reported: Paneer Tikka (milk)." in out["response"]
    # Blank allergens are "not specified", never "allergen-free".
    assert "Allergens are not specified for Lemon Soda" in out["response"]
    assert out["messages"][0].content == out["response"]


def test_cart_notes_are_not_repeated_on_unrelated_messages():
    state = {
        "response": "Yes, we have Wi-Fi.",
        "intent": "general_question",
        "allergens": ["milk"],
        "allergens_asked": True,
        "cart_lines": [{"name": "Paneer Tikka", "allergens": ["dairy"]}, {"name": "Lemon Soda", "allergens": []}],
    }
    assert add_follow_ups(state)["response"] == "Yes, we have Wi-Fi."
    # A newly declared allergy, typed or tapped, re-checks the cart.
    assert "Paneer Tikka (milk)" in add_follow_ups({**state, "intent": "preference_only"})["response"]
    tapped = {**state, "selected_options": {"allergens": ["milk"]}}
    assert "Paneer Tikka (milk)" in add_follow_ups(tapped)["response"]
