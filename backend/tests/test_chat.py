"""
Tests for chat message persistence and history conversion.
"""

from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import MagicMock

import pytest

from langchain_core.messages import AIMessage, HumanMessage

from app.database.models.chat import ChatMessage
from app.llm.models import ChatReply
from app.schemas.cart_schema import CartResponse
from app.services.chat_service import (
    save_chat_message,
    get_chat_history,
    to_langchain_messages,
)


def test_save_user_message():
    """Verify that a user message is persisted successfully."""

    db = MagicMock()
    session_id = uuid4()

    message = save_chat_message(
        db=db,
        session_id=session_id,
        role="user",
        content="  I want a vegetarian pizza.  ",
    )

    db.add.assert_called_once_with(message)
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(message)

    assert message.session_id == session_id
    assert message.role == "user"
    assert message.content == "I want a vegetarian pizza."


def test_save_assistant_message():
    """Verify that an assistant response is persisted."""

    db = MagicMock()
    session_id = uuid4()

    message = save_chat_message(
        db=db,
        session_id=session_id,
        role="assistant",
        content="Sure! I can help you with that.",
    )

    assert message.role == "assistant"
    assert message.content == "Sure! I can help you with that."

    db.commit.assert_called_once()


def test_save_message_rejects_invalid_role():
    """Verify that unsupported message roles are rejected."""

    db = MagicMock()

    with pytest.raises(ValueError):
        save_chat_message(
            db=db,
            session_id=uuid4(),
            role="system",
            content="Invalid role",
        )

    db.add.assert_not_called()


def test_save_message_rolls_back_on_failure():
    """Verify transaction rollback when database persistence fails."""

    db = MagicMock()
    db.commit.side_effect = RuntimeError("Database failure")

    with pytest.raises(RuntimeError):
        save_chat_message(
            db=db,
            session_id=uuid4(),
            role="user",
            content="Hello",
        )

    db.rollback.assert_called_once()


def test_get_chat_history():
    """Verify that messages are returned chronologically."""

    db = MagicMock()
    session_id = uuid4()

    first = MagicMock(spec=ChatMessage)
    second = MagicMock(spec=ChatMessage)
    third = MagicMock(spec=ChatMessage)

    # Database query returns newest messages first.
    db.execute.return_value.scalars.return_value.all.return_value = [
        third,
        second,
        first,
    ]

    messages = get_chat_history(
        db=db,
        session_id=session_id,
        limit=3,
    )

    assert messages == [first, second, third]


def test_convert_to_langchain_messages():
    """Verify database messages are converted correctly."""

    user_message = ChatMessage(
        id=1,
        role="user",
        content="Hello",
        session_id=uuid4(),
    )

    assistant_message = ChatMessage(
        id=2,
        role="assistant",
        content="Hi! How can I help?",
        session_id=user_message.session_id,
    )

    messages = to_langchain_messages(
        [user_message, assistant_message]
    )

    assert len(messages) == 2

    assert isinstance(messages[0], HumanMessage)
    assert isinstance(messages[1], AIMessage)

    assert messages[0].content == "Hello"
    assert messages[1].content == "Hi! How can I help?"

    assert messages[0].id == "db-1"
    assert messages[1].id == "db-2"


@pytest.mark.asyncio
async def test_has_allergies_without_specifics_asks_followup_and_skips_retrieval():
    """Verify 'I have allergies' without specifics asks which allergens and never calls retrieval."""
    from app.llm.graph import build_graph
    from app.llm.models import UserInputAnalysis

    retrieval_calls = []

    def fake_retrieval(*args, **kwargs):
        retrieval_calls.append(args)
        return []

    class FakeStructuredLLM:
        def invoke(self, messages):
            return UserInputAnalysis(
                intent="recommendation",
                allergies_unnamed=True,
            )

    class FakeLLM:
        def with_structured_output(self, schema):
            if schema is ChatReply:
                return SimpleNamespace(invoke=lambda m: ChatReply(reply=self.invoke(m).content))
            return FakeStructuredLLM()

        def invoke(self, messages):
            return AIMessage(content="Here are some dishes.")

    graph = build_graph(FakeLLM(), fake_retrieval)
    config = {"configurable": {"thread_id": str(uuid4())}}

    res1 = await graph.ainvoke(
        {"user_query": "I have allergies", "messages": [HumanMessage(content="I have allergies")]},
        config=config,
    )
    assert retrieval_calls == []
    assert "which specific allergens" in res1["response"].lower()

    # Follow-up menu request while allergens are still unspecified must still ask, not crash.
    res2 = await graph.ainvoke(
        {"user_query": "show me pizza", "messages": [HumanMessage(content="show me pizza")]},
        config=config,
    )
    assert retrieval_calls == []
    assert "which specific allergens" in res2["response"].lower()


def test_selected_options_validation_rejects_invalid_values_with_422():
    """Verify invalid selected_options return HTTP 422 from FastAPI validation."""
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    res_diet = client.post(
        "/api/v1/chat",
        json={
            "session_id": str(uuid4()),
            "message": "hi",
            "selected_options": {"dietary": "keto"},
        },
    )
    assert res_diet.status_code == 422

    res_alg = client.post(
        "/api/v1/chat",
        json={
            "session_id": str(uuid4()),
            "message": "hi",
            "selected_options": {"allergens": ["x" * 51]},
        },
    )
    assert res_alg.status_code == 422


@pytest.mark.asyncio
async def test_removing_allergy_chip_does_not_readd_via_llm(monkeypatch):
    """Verify selected_options.allergens=['none'] prevents LLM from re-adding removed allergen."""
    from types import SimpleNamespace
    from app.api.v1.endpoints import chat_endpoint
    from app.llm.graph import build_graph
    from app.llm.models import UserInputAnalysis
    from app.schemas.chat_schema import ChatRequest, SelectedOptions

    class FakeStructuredLLM:
        def invoke(self, messages):
            # Simulate LLM misinterpreting "Remove allergy for milk" as having a milk allergy.
            return UserInputAnalysis(
                intent="preference_only",
                allergens=["milk"],
            )

    class FakeLLM:
        def with_structured_output(self, schema):
            if schema is ChatReply:
                return SimpleNamespace(invoke=lambda m: ChatReply(reply=self.invoke(m).content))
            return FakeStructuredLLM()

        def invoke(self, messages):
            return AIMessage(content="Got it, I've updated your preferences.")

    graph = build_graph(FakeLLM(), lambda *a, **kw: [])
    session_id = uuid4()
    fake_session = SimpleNamespace(session_id=session_id, cafe_id="CAFE001", preferences=None)

    fake_request = MagicMock()
    fake_request.app.state.graph = graph

    monkeypatch.setattr(chat_endpoint.chat_limiter, "check", lambda *a, **kw: None)
    monkeypatch.setattr(chat_endpoint.chat_ip_limiter, "check", lambda *a, **kw: None)
    monkeypatch.setattr(chat_endpoint, "validate_session_active", lambda db, session_id, slide_activity: fake_session)
    monkeypatch.setattr(chat_endpoint, "save_chat_message", lambda **kw: None)
    monkeypatch.setattr(chat_endpoint, "get_cafe_menu_summary", lambda db, cafe_id: [])
    monkeypatch.setattr(chat_endpoint.cart_service, "cart_snapshot", lambda db, sid, cafe_id=None: CartResponse(session_id=sid, version=1))

    fake_db = MagicMock()
    fake_db.get.return_value = SimpleNamespace(name="Test Cafe", tagline="Cafe", cuisine="Global", info=None)

    await chat_endpoint.chat(
        payload=ChatRequest(
            session_id=session_id,
            message="Remove allergy for milk",
            selected_options=SelectedOptions(allergens=["none"]),
        ),
        request=fake_request,
        db=fake_db,
    )

    state = await graph.aget_state({"configurable": {"thread_id": str(session_id)}})
    assert state.values["allergens"] == []
    assert state.values["allergens_asked"] is True


@pytest.mark.asyncio
async def test_two_turn_recommendation_then_greeting_clears_suggestions_and_options(monkeypatch):
    """Verify turn 2 (greeting) does not repeat turn 1's suggestions or option chips."""
    from decimal import Decimal
    from types import SimpleNamespace
    from app.api.v1.endpoints import chat_endpoint
    from app.llm.graph import build_graph
    from app.llm.models import UserInputAnalysis
    from app.schemas.chat_schema import ChatRequest

    class FakeStructuredLLM:
        def invoke(self, messages):
            text = messages[-1].content.lower()
            if "thanks" in text:
                return UserInputAnalysis(intent="greeting")
            return UserInputAnalysis(intent="recommendation")

    class FakeLLM:
        def with_structured_output(self, schema):
            if schema is ChatReply:
                return SimpleNamespace(invoke=lambda m: ChatReply(reply=self.invoke(m).content))
            return FakeStructuredLLM()

        def invoke(self, messages):
            return AIMessage(content="Sure, here you go!")

    def fake_retrieval(*args, **kwargs):
        return [
            {
                "id": 1,
                "name": "Margherita Pizza",
                "price": Decimal("250.00"),
                "diet_label": "veg",
                "allergens": ["milk"],
                "description": "Classic cheese pizza",
            },
            {
                "id": 2,
                "name": "Chicken Biryani",
                "price": Decimal("300.00"),
                "diet_label": "non_veg",
                "allergens": [],
                "description": "Spiced rice",
            },
        ]

    graph = build_graph(FakeLLM(), fake_retrieval)
    session_id = uuid4()
    fake_session = SimpleNamespace(session_id=session_id, cafe_id="CAFE001", preferences=None)

    fake_request = MagicMock()
    fake_request.app.state.graph = graph

    monkeypatch.setattr(chat_endpoint.chat_limiter, "check", lambda *a, **kw: None)
    monkeypatch.setattr(chat_endpoint.chat_ip_limiter, "check", lambda *a, **kw: None)
    monkeypatch.setattr(chat_endpoint, "validate_session_active", lambda db, session_id, slide_activity: fake_session)
    monkeypatch.setattr(chat_endpoint, "save_chat_message", lambda **kw: None)
    monkeypatch.setattr(chat_endpoint, "get_cafe_menu_summary", lambda db, cafe_id: [])
    monkeypatch.setattr(chat_endpoint.cart_service, "cart_snapshot", lambda db, sid, cafe_id=None: CartResponse(session_id=sid, version=1))

    fake_db = MagicMock()
    fake_db.get.return_value = SimpleNamespace(name="Test Cafe", tagline="Cafe", cuisine="Global", info=None)

    # Turn 1: the dishes differ in diet, so the question comes first and no dish is shown yet.
    res1 = await chat_endpoint.chat(
        payload=ChatRequest(session_id=session_id, message="show me food"),
        request=fake_request,
        db=fake_db,
    )
    assert res1.suggestions == []
    assert res1.options.key == "dietary"

    # The answer brings the dishes that were asked for.
    answered = await chat_endpoint.chat(
        payload=ChatRequest(session_id=session_id, message="No Preference",
                            selected_options={"dietary": "no_preference"}),
        request=fake_request,
        db=fake_db,
    )
    assert len(answered.suggestions) == 2 and answered.options is None

    # Turn 2: greeting must return empty suggestions and no options.
    res2 = await chat_endpoint.chat(
        payload=ChatRequest(session_id=session_id, message="thanks!"),
        request=fake_request,
        db=fake_db,
    )
    assert res2.suggestions == []
    assert res2.options is None
