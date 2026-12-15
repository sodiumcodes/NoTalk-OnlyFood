"""Allergy and diet preferences must survive a restart. LLM and retrieval are faked."""
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.v1.endpoints import chat_endpoint
from app.llm.graph import build_graph
from app.llm.models import ChatReply, UserInputAnalysis
from app.schemas.cart_schema import CartResponse
from app.schemas.chat_schema import ChatRequest, SelectedOptions
from app.services import session_service


class _LLM:
    def with_structured_output(self, schema):
        if schema is ChatReply:
            return SimpleNamespace(invoke=lambda messages: ChatReply(reply="Sure thing!"))
        return SimpleNamespace(invoke=self._analyse)

    def _analyse(self, messages):
        if "allergic" in messages[-1].content:
            return UserInputAnalysis(intent="recommendation", allergens=["peanuts"])
        return UserInputAnalysis(intent="recommendation")


class _Chat:
    """Drives the chat endpoint with preferences stored on a fake session row."""

    def __init__(self, monkeypatch):
        self.row = SimpleNamespace(cafe_id="CAFE001", preferences=None)
        self.session_id = uuid4()
        self.retrievals = []
        self.retrieval_error = None
        self.cart = None
        self.restart()

        for name, value in {
            "validate_session_active": lambda **kw: self.row,
            "save_chat_message": lambda **kw: None,
            "get_chat_history": lambda **kw: [],
            "get_cafe_menu_summary": lambda **kw: [],
            "save_preferences": self._save,
        }.items():
            monkeypatch.setattr(chat_endpoint, name, value)
        monkeypatch.setattr(chat_endpoint.chat_limiter, "check", lambda *a, **kw: None)
        monkeypatch.setattr(chat_endpoint.chat_ip_limiter, "check", lambda *a, **kw: None)
        monkeypatch.setattr(chat_endpoint.cart_service, "cart_snapshot",
                            lambda db, sid, cafe_id=None: self.cart or CartResponse(session_id=sid, version=1))

    def _save(self, db, session_id, state):
        self.row.preferences = session_service.pick_preferences(state)

    def _retrieve(self, dietary_preference, allergens, query, cafe_id, **kwargs):
        if self.retrieval_error:
            raise self.retrieval_error
        self.retrievals.append((dietary_preference, list(allergens)))
        return []

    def restart(self):
        # A new graph has an empty in-memory checkpointer, like a restarted server.
        self.graph = build_graph(_LLM(), self._retrieve)

    async def say(self, message, **options):
        request = MagicMock()
        request.app.state.graph = self.graph
        db = MagicMock()
        db.get.return_value = SimpleNamespace(name="Test Cafe", tagline=None, cuisine=None, info=None)
        payload = ChatRequest(session_id=self.session_id, message=message,
                              selected_options=SelectedOptions(**options) if options else None)
        return await chat_endpoint.chat(payload=payload, request=request, db=db)


@pytest.mark.asyncio
async def test_allergies_and_asked_flags_survive_a_restart(monkeypatch):
    chat = _Chat(monkeypatch)
    await chat.say("I am allergic to peanuts")
    chat.restart()
    await chat.say("suggest something")

    assert chat.retrievals[-1] == ("no_preference", ["peanuts"])
    state = await chat.graph.aget_state({"configurable": {"thread_id": str(chat.session_id)}})
    assert state.values["allergens_asked"] is True and state.values["allergens"] == ["peanuts"]


@pytest.mark.asyncio
async def test_saved_preferences_win_over_stale_memory(monkeypatch):
    chat = _Chat(monkeypatch)
    await chat.say("suggest something")
    # Another server process recorded these since this one last saw the session.
    chat.row.preferences = {**chat.row.preferences, "allergens": ["soy"], "allergens_asked": True}
    await chat.say("suggest something")
    assert chat.retrievals[-1][1] == ["soy"]


@pytest.mark.asyncio
async def test_tapped_options_override_saved_preferences(monkeypatch):
    chat = _Chat(monkeypatch)
    await chat.say("I am allergic to peanuts")
    await chat.say("suggest something", allergens=["none"], dietary="veg")
    assert chat.retrievals[-1] == ("veg", [])
    assert chat.row.preferences["allergens"] == [] and chat.row.preferences["dietary_preference"] == "veg"


@pytest.mark.asyncio
async def test_allergy_is_saved_even_when_the_turn_fails(monkeypatch):
    chat = _Chat(monkeypatch)
    chat.retrieval_error = RuntimeError("search down")
    with pytest.raises(HTTPException) as exc_info:
        await chat.say("I am allergic to peanuts")
    assert exc_info.value.status_code == 503
    assert chat.row.preferences["allergens"] == ["peanuts"]


@pytest.mark.asyncio
async def test_failing_to_save_is_reported_to_the_customer(monkeypatch):
    chat = _Chat(monkeypatch)

    def broken_save(db, session_id, state):
        raise RuntimeError("database down")

    monkeypatch.setattr(chat_endpoint, "save_preferences", broken_save)
    with pytest.raises(HTTPException) as exc_info:
        await chat.say("I am allergic to peanuts")
    assert exc_info.value.status_code == 503


@pytest.mark.asyncio
async def test_removing_one_allergy_keeps_the_others(monkeypatch):
    chat = _Chat(monkeypatch)
    chat.row.preferences = {"allergens": ["milk", "soy"], "allergens_asked": True}
    # The chips send every allergy still selected.
    await chat.say("Allergies: Soy", allergens=["soy"])
    assert chat.row.preferences["allergens"] == ["soy"]
