"""End-to-end: a staff update keeps the dish searchable. The embedding provider is mocked."""
import pytest
from sqlalchemy import select

from app.core import security
from app.core.config import settings
from app.database.models import StaffUser
from app.database.models.menu import MenuEmbedding, MenuItem
from app.services import embedding_sync

pytestmark = pytest.mark.e2e


class _FakeEmbeddingService:
    def embed_documents(self, texts):
        return [[0.5] * settings.EMBEDDING_DIM for _ in texts]

    def close(self):
        pass


def test_staff_updates_create_and_replace_the_embedding(client, db_session, monkeypatch):
    monkeypatch.setattr(security.settings, "JWT_SECRET_KEY", "test-secret-key-at-least-32-chars")
    monkeypatch.setattr(embedding_sync, "EmbeddingService", _FakeEmbeddingService)
    # Every staff request looks the account up in the database.
    db_session.add(StaffUser(cafe_id="CAFE001", username="staff", password_hash="unused"))
    db_session.commit()
    auth = {"Authorization": f"Bearer {security.create_staff_token('staff', 'CAFE001')}"}

    def stored_text():
        db_session.expire_all()
        return db_session.scalar(select(MenuEmbedding.embedded_text).where(MenuEmbedding.item_id == 5))

    def timestamps_match():
        db_session.expire_all()
        item = db_session.get(MenuItem, 5)
        return item.created_at == item.updated_at

    assert stored_text() is None
    res = client.patch("/api/v1/staff/menu/5/availability", json={"is_available": True}, headers=auth)
    assert res.status_code == 200
    assert "Name: Cold Coffee" in stored_text()
    assert timestamps_match()

    res = client.patch("/api/v1/staff/menu/5", json={"allergens": ["milk", "soy"]}, headers=auth)
    assert res.status_code == 200
    assert "Allergens: milk, soy" in stored_text()
    assert timestamps_match()

    # An update that leaves the text alone is checked and reset too.
    res = client.patch("/api/v1/staff/menu/5/availability", json={"is_available": False}, headers=auth)
    assert res.status_code == 200
    assert timestamps_match()
