
"""
Tests for customer session management.
"""

from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.database.models.session import ChatSession
from app.services import session_service


def test_create_chat_session():
    """Verify that a new chat session is created for a valid cafe."""
    from app.database.models.cafe import Cafe

    db = MagicMock()
    db.get.return_value = Cafe(cafe_id="CAFE001", name="Test Cafe")

    chat_session = session_service.create_chat_session(db, cafe_id="CAFE001")

    db.add.assert_called_once_with(chat_session)
    db.commit.assert_called_once()
    db.refresh.assert_called_once_with(chat_session)
    assert isinstance(chat_session, ChatSession)
    assert chat_session.cafe_id == "CAFE001"


def test_create_session_rolls_back_on_failure():
    """Verify rollback when session creation fails."""
    from app.database.models.cafe import Cafe

    db = MagicMock()
    db.get.return_value = Cafe(cafe_id="CAFE001", name="Test Cafe")
    db.commit.side_effect = RuntimeError("Database failure")

    with pytest.raises(RuntimeError):
        session_service.create_chat_session(db, cafe_id="CAFE001")

    db.rollback.assert_called_once()


def test_get_chat_session():
    """Verify that an existing session can be retrieved."""

    db = MagicMock()
    session_id = uuid4()

    expected_session = MagicMock(spec=ChatSession)

    db.execute.return_value.scalar_one_or_none.return_value = (
        expected_session
    )

    result = session_service.get_chat_session(
        db=db,
        session_id=session_id,
    )

    assert result == expected_session
    db.execute.assert_called_once()


def test_get_missing_chat_session():
    """Verify that a missing session returns None."""

    db = MagicMock()

    db.execute.return_value.scalar_one_or_none.return_value = None

    result = session_service.get_chat_session(
        db=db,
        session_id=uuid4(),
    )

    assert result is None


def test_session_endpoint_create_success(monkeypatch):
    """Verify session creation endpoint returns 201 with a valid session UUID."""
    from fastapi.testclient import TestClient
    from app.main import app
    from app.database.connection import get_db
    from app.core.rate_limit import session_limiter
    from app.services import session_service
    from app.database.models.session import ChatSession

    session_limiter.requests.clear()
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    fake_session = ChatSession(id=uuid4(), cafe_id="CAFE001")
    monkeypatch.setattr("app.api.v1.endpoints.sessions_endpoint.create_chat_session", lambda db, cafe_id: fake_session)

    try:
        with TestClient(app) as client:
            res = client.post("/api/v1/sessions", json={"cafe_id": "CAFE001"})
            assert res.status_code == 201
            data = res.json()
            assert "session_id" in data
            assert data["cafe_id"] == "CAFE001"
            assert len(data["session_id"]) == 36
    finally:
        app.dependency_overrides.clear()


def test_session_endpoint_rate_limit_exceeded(monkeypatch):
    """Verify session creation returns 429 when rate limit is exceeded."""
    from fastapi.testclient import TestClient
    from app.main import app
    from app.database.connection import get_db
    from app.core.rate_limit import session_limiter
    from app.services import session_service
    from app.database.models.session import ChatSession

    session_limiter.requests.clear()
    # Not the configured limit, which backend/.env can change.
    monkeypatch.setattr(session_limiter, "limit", 5)
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    fake_session = ChatSession(id=uuid4(), cafe_id="CAFE001")
    monkeypatch.setattr("app.api.v1.endpoints.sessions_endpoint.create_chat_session", lambda db, cafe_id: fake_session)

    try:
        with TestClient(app) as client:
            # Send 5 allowed requests
            for _ in range(5):
                r = client.post("/api/v1/sessions", json={"cafe_id": "CAFE001"})
                assert r.status_code == 201
            # 6th request trips the rate limiter
            r6 = client.post("/api/v1/sessions", json={"cafe_id": "CAFE001"})
            assert r6.status_code == 429
            assert "rate limit exceeded" in r6.json()["detail"].lower()
    finally:
        app.dependency_overrides.clear()
        session_limiter.requests.clear()

