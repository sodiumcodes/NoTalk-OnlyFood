"""Tests for re-embedding a menu item after a staff update. The embedding provider is mocked."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from app.core.config import settings
from app.database.models import MenuItem
from app.database.models.menu import MenuEmbedding
from app.services import embedding_sync

CREATED = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _item(updated=True, **fields):
    values = dict(id=7, cafe_id="CAFE001", name="Pasta", description="Creamy pasta", category="Mains",
                  allergens=["dairy"], price=Decimal("220"), is_available=True, deleted_at=None,
                  created_at=CREATED, updated_at=CREATED + timedelta(hours=1) if updated else CREATED)
    return MenuItem(**{**values, **fields})


def _setup(monkeypatch, item, embedding=None, vector=(0.5,), error=None, on_embed=None):
    db = MagicMock()
    db.get.side_effect = lambda model, id_, **_: item if model is MenuItem else embedding
    db.__enter__.return_value = db
    monkeypatch.setattr(embedding_sync, "SessionLocal", lambda: db)
    service = MagicMock()

    def embed(texts):
        if error:
            raise error
        if on_embed:
            on_embed()
        return [list(vector)]

    service.embed_documents.side_effect = embed
    monkeypatch.setattr(embedding_sync, "EmbeddingService", lambda: service)
    return db, service


def _old_embedding(text="old text"):
    return MenuEmbedding(item_id=7, embedded_text=text, model=settings.EMBEDDING_MODEL, embedding=[0.1])


def test_updated_item_gets_its_embedding_replaced(monkeypatch):
    old = _old_embedding()
    db, _ = _setup(monkeypatch, _item(), old)
    assert embedding_sync.sync_item_embedding(7) is True
    assert "Allergens: dairy" in old.embedded_text and old.embedding == [0.5]
    db.commit.assert_called_once()


def test_updated_item_without_an_embedding_gets_one(monkeypatch):
    db, _ = _setup(monkeypatch, _item())
    assert embedding_sync.sync_item_embedding(7) is True
    assert db.add.call_args.args[0].item_id == 7


@pytest.mark.parametrize("item", [
    _item(updated=False),                            # no update left to check
    _item(deleted_at=CREATED),                       # removed from the menu
])
def test_nothing_happens_without_an_update_to_check(monkeypatch, item):
    db, service = _setup(monkeypatch, item)
    assert embedding_sync.sync_item_embedding(7) is False
    service.embed_documents.assert_not_called()
    db.commit.assert_not_called()


def test_update_leaving_the_text_alone_is_marked_checked_without_a_provider_call(monkeypatch):
    item = _item(is_available=False)
    db, service = _setup(monkeypatch, item, _old_embedding(embedding_sync.item_embedding_text(item)))
    assert embedding_sync.sync_item_embedding(7) is False
    service.embed_documents.assert_not_called()
    assert "created_at=menu_items.updated_at" in str(db.execute.call_args.args[0])
    db.commit.assert_called_once()


def test_provider_failure_keeps_the_old_embedding(monkeypatch):
    old = _old_embedding()
    db, _ = _setup(monkeypatch, _item(), old, error=RuntimeError("provider down"))
    assert embedding_sync.sync_item_embedding(7) is False
    assert old.embedded_text == "old text" and old.embedding == [0.1]
    db.commit.assert_not_called()


def test_vector_for_outdated_text_is_not_saved(monkeypatch):
    item, old = _item(), _old_embedding()
    db, _ = _setup(monkeypatch, item, old, on_embed=lambda: setattr(item, "category", "Specials"))
    assert embedding_sync.sync_item_embedding(7) is False
    assert old.embedded_text == "old text"
    db.commit.assert_not_called()


def test_staff_menu_updates_schedule_a_sync(monkeypatch):
    from fastapi.testclient import TestClient
    from app.api.v1.endpoints import staff_endpoint
    from app.core.security import get_staff_cafe_id
    from app.database.connection import get_db
    from app.main import app
    from app.schemas.staff_schema import MenuItemStaffResponse

    response = MenuItemStaffResponse(id=7, cafe_id="CAFE001", name="Pasta", price=Decimal("220"),
                                     is_available=True, needs_review=False)
    synced = []
    monkeypatch.setattr(staff_endpoint.staff_service, "toggle_item_availability", lambda *a, **k: response)
    monkeypatch.setattr(staff_endpoint.staff_service, "review_menu_item", lambda *a, **k: (response, True))
    monkeypatch.setattr(staff_endpoint.embedding_sync, "sync_item_embedding", synced.append)
    app.dependency_overrides[get_db] = lambda: MagicMock()
    app.dependency_overrides[get_staff_cafe_id] = lambda: "CAFE001"
    try:
        client = TestClient(app)
        assert client.patch("/api/v1/staff/menu/7/availability", json={"is_available": True}).status_code == 200
        assert client.patch("/api/v1/staff/menu/7", json={"category": "Specials"}).status_code == 200
    finally:
        app.dependency_overrides.clear()
    assert synced == [7, 7]
