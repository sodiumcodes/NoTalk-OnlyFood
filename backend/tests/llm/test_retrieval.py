"""Tests for cafe-scoped retrieval filters: diet and allergens run in SQL with word boundaries."""
import pytest
from sqlalchemy.dialects import postgresql
from app.database.models import MenuItem
from app.errors.embedding_error import EmbeddingError
from app.llm import retrieval


def _sql(conditions) -> str:
    return " AND ".join(str(c.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})) for c in conditions)


def test_base_filters_without_preferences():
    base = retrieval.build_menu_filters(cafe_id="CAFE001", dietary_preference="no_preference", allergens=[])
    assert len(base) == 3


def test_diet_preference_filters_in_sql():
    sql = _sql(retrieval.build_menu_filters(cafe_id="CAFE001", dietary_preference="egg", allergens=[]))
    assert "diet_label IN ('veg', 'egg')" in sql or "diet_label IN ('egg', 'veg')" in sql
    # Legacy hyphenated input is still understood.
    assert len(retrieval.build_menu_filters("CAFE001", "non-veg", [])) == 4
    with pytest.raises(ValueError, match="Unsupported dietary preference"):
        retrieval.build_menu_filters("CAFE001", "keto", [])


def test_allergen_filters_use_word_boundaries_and_aliases():
    pattern = retrieval.allergen_regex(["Dairy"])
    assert pattern.startswith(r"\m(") and pattern.endswith(r")s?\M")
    assert "ghee" in pattern and "paneer" in pattern

    # Nuts and peanuts are avoided together.
    nut_pattern = retrieval.allergen_regex(["peanuts"])
    assert "peanut" in nut_pattern and "cashew" in nut_pattern

    filters = retrieval.build_menu_filters("CAFE001", "no_preference", ["milk"])
    assert len(filters) == 5  # base 3 + allergens column + description

    assert retrieval.allergen_regex([]) is None
    assert retrieval.allergen_regex([" ", ""]) is None


def test_retrieve_rejects_empty_query_and_wrong_dimension(monkeypatch):
    class FakeEmbeddingService:
        def embed_query(self, query):
            return [0.1, 0.2]

        def close(self):
            pass

    monkeypatch.setattr(retrieval.settings, "EMBEDDING_DIM", 384)
    monkeypatch.setattr(retrieval, "EmbeddingService", FakeEmbeddingService)
    retriever = retrieval.MenuRetriever()
    assert retriever.top_k == retrieval.settings.RETRIEVAL_TOP_K

    with pytest.raises(ValueError, match="query cannot be empty"):
        retriever.retrieve("veg", [], "   ", cafe_id="CAFE001")
    with pytest.raises(ValueError, match="dimension does not match"):
        retriever.retrieve("veg", [], "spicy food", cafe_id="CAFE001")


def _dish(item_id, name, category, description="Tasty"):
    return MenuItem(id=item_id, cafe_id="CAFE001", name=name, category=category, description=description, price=100)


MENU = [
    _dish(1, "Crispy Corn", "Starters", "Sweet corn with a light spice coating."),
    _dish(2, "Cappuccino", "Beverages", "Espresso with milk foam."),
    _dish(3, "Classic Veg Burger", "Burgers & Sides"),
    _dish(4, "Peri Peri Fries", "Starters"),
    _dish(5, "Litchi Cooler", "Desserts & Drinks", "Sparkling litchi drink."),
    _dish(6, "Chocolate Brownie", "Desserts & Drinks"),
]


@pytest.mark.parametrize(
    ("query", "expected"),
    [("Recommend a drink", ["Litchi Cooler"]), ("burgers", ["Classic Veg Burger"]),
     ("Something spicy", ["Peri Peri Fries"])],
)
def test_word_search_finds_dishes_in_customer_words(query, expected):
    assert [i.name for i in retrieval.rank_by_words(MENU, query)] == expected


def test_word_search_keeps_the_menu_when_nothing_matches():
    assert retrieval.rank_by_words(MENU, "What's popular?") == MENU


class _FakeDb:
    """Records the statement, so the test can check which filters reached the database."""
    statements = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def scalars(self, stmt):
        self.statements.append(stmt)
        return iter(MENU)


def test_retrieve_uses_word_search_with_the_same_filters_when_embeddings_fail(monkeypatch):
    class OutOfQuota:
        def embed_query(self, query):
            raise EmbeddingError("429 free-models-per-day")

    monkeypatch.setattr(retrieval, "EmbeddingService", OutOfQuota)
    monkeypatch.setattr(retrieval, "SessionLocal", _FakeDb)
    _FakeDb.statements.clear()

    found = retrieval.MenuRetriever(top_k=1).retrieve("veg", ["milk"], "something spicy", cafe_id="CAFE001", max_price=150)

    assert [i["name"] for i in found] == ["Peri Peri Fries"]
    sql = _sql([_FakeDb.statements[0].whereclause])
    for part in ("cafe_id = 'CAFE001'", "is_available IS true", "diet_label IN ('veg')", "!~*", "price < 150"):
        assert part in sql


def test_same_text_is_embedded_once(monkeypatch):
    calls = []

    class Counting:
        def embed_query(self, query):
            calls.append(query)
            return [0.1]

    monkeypatch.setattr(retrieval, "EmbeddingService", Counting)
    retriever = retrieval.MenuRetriever()
    for _ in range(2):
        # The wrong dimension stops the search before it reaches the database.
        with pytest.raises(ValueError, match="dimension"):
            retriever.retrieve("veg", [], "Recommend a drink", cafe_id="CAFE001")
    assert calls == ["Recommend a drink"]
