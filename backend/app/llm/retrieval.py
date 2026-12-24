"""Cafe-scoped semantic menu retriever.

All hard filters (cafe, availability, deletion, diet, allergens, price ceiling) run in SQL
before the vector ranking, so the top-k result is never shrunk by a later Python pass.
"""

import logging
import re
from decimal import Decimal
from functools import lru_cache
from sqlalchemy import cast, func, or_, select, text
from pgvector.sqlalchemy import HALFVEC
from app.core.config import settings
from app.core.dietary import ALLOWED_DIET_LABELS, avoid_set, keywords_for, normalize_dietary_preference
from app.database.connection import SessionLocal
from app.database.models.menu import MenuEmbedding, MenuItem
from app.errors.embedding_error import EmbeddingError
from app.llm.embeddings import EmbeddingService

logger = logging.getLogger(__name__)

# Words customers use that the menu spells differently, for the word search below.
_RELATED_WORDS = {
    "drink": "beverage coffee tea cooler lassi shake juice latte smoothie soda",
    "beverage": "drink coffee tea cooler lassi shake juice latte smoothie soda",
    "spicy": "spice chilli masala schezwan peri",
    "hot": "soup steamed cappuccino espresso chai",
    "warm": "soup steamed cappuccino espresso chai",
    "sweet": "dessert cake chocolate",
    "dessert": "sweet cake",
    "breakfast": "tiffin brunch",
    "vegetarian": "veg vegetable",
}
_IGNORED_WORDS = set(
    "a an and any are can dish do food for get give good have i in is it like me my of on or please "
    "recommend show some something suggest that the to want what with you".split()
)


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _words(value: str | None) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z]+", (value or "").lower())}


def rank_by_words(items: list[MenuItem], query: str) -> list[MenuItem]:
    """Order dishes by the words they share with the query; a name match counts most."""
    asked = _words(query) - _IGNORED_WORDS
    related = {_stem(w) for word in asked for w in _RELATED_WORDS.get(word, "").split()}

    def score(item: MenuItem) -> int:
        fields = ((3, _words(item.name)), (2, _words(item.category)), (1, _words(item.description)))
        return sum(weight * (2 * len(asked & words) + len(related & words)) for weight, words in fields)

    scored = [(score(item), item) for item in items]
    # Weak matches are dropped, such as a brownie filed under "Desserts & Drinks" for "a drink".
    # With no match at all ("what's popular?") any dish that passed the filters will do.
    best = max((value for value, _ in scored), default=0)
    matched = [pair for pair in scored if pair[0] >= best / 2]
    return [item for _, item in sorted(matched, key=lambda pair: -pair[0])]


def allergen_regex(allergens: list[str] | None) -> str | None:
    """Postgres word-boundary regex for everything a customer must avoid, or None if nothing declared."""
    avoid = avoid_set(allergens)
    if not avoid:
        return None
    words = sorted(keywords_for(avoid) | avoid)
    # \m and \M are Postgres word boundaries, so "nut" never matches "coconut".
    return r"\m(" + "|".join(re.escape(w) for w in words) + r")s?\M"


def build_menu_filters(cafe_id: str, dietary_preference: str | None, allergens: list[str] | None) -> list:
    """SQL hard filters for menu retrieval."""
    conditions = [
        MenuItem.cafe_id == cafe_id,
        MenuItem.deleted_at.is_(None),
        MenuItem.is_available.is_(True),
    ]

    preference = normalize_dietary_preference(dietary_preference or "no_preference")
    if preference is None:
        raise ValueError(f"Unsupported dietary preference: {dietary_preference}")
    if preference != "no_preference":
        # Items with an unclear diet label are hidden once a preference is set.
        conditions.append(MenuItem.diet_label.in_(ALLOWED_DIET_LABELS[preference]))

    pattern = allergen_regex(allergens)
    if pattern:
        # !~* is a case-insensitive "does not match". A blank allergens column means
        # "not specified", so the description is still checked.
        conditions.append(
            or_(
                MenuItem.allergens.is_(None),
                func.array_to_string(MenuItem.allergens, ",").op("!~*", is_comparison=True)(pattern),
            )
        )
        conditions.append(MenuItem.description.op("!~*", is_comparison=True)(pattern))

    return conditions


def _item_dict(item: MenuItem, similarity_score: float | None) -> dict:
    return {
        "id": item.id,
        "cafe_id": item.cafe_id,
        "name": item.name,
        "description": item.description,
        "price": float(item.price),
        "category": item.category,
        "image_url": item.image_url,
        "diet_label": item.diet_label,
        "diet_reason": item.diet_reason,
        "allergens": item.allergens,
        # Ranking score, not a probability. None for the word search.
        "similarity_score": similarity_score,
    }


class MenuRetriever:
    """Retrieves relevant, available menu items for one cafe."""

    def __init__(self, top_k: int | None = None):
        self.top_k = top_k if top_k is not None else settings.RETRIEVAL_TOP_K
        self.embedding_service = EmbeddingService()
        # Many customers send the same text (the starter buttons), and the provider limits calls per day.
        self._embed_query = lru_cache(maxsize=512)(self.embedding_service.embed_query)

    def retrieve(
        self,
        dietary_preference: str,
        allergens: list[str],
        query: str,
        cafe_id: str,
        max_price: Decimal | None = None,
    ) -> list[dict]:
        """Embed the query, apply hard filters, and return the top-k closest items."""
        if not query or not query.strip():
            raise ValueError("Customer query cannot be empty.")

        filters = build_menu_filters(cafe_id=cafe_id, dietary_preference=dietary_preference, allergens=allergens)
        # Set for "something cheaper": only dishes strictly below this price.
        if max_price is not None:
            filters.append(MenuItem.price < max_price)

        try:
            query_vector = self._embed_query(query.strip())
        except EmbeddingError:
            # The provider is down or out of quota: a plainer search beats no reply.
            logger.warning("Query embedding failed; using the word search.", exc_info=True)
            return self._search_by_words(query, filters)
        if len(query_vector) != settings.EMBEDDING_DIM:
            raise ValueError("Query embedding dimension does not match configured embedding dimension.")

        # Cast to half precision so the HNSW halfvec index can be used.
        distance = cast(MenuEmbedding.embedding, HALFVEC(settings.EMBEDDING_DIM)).cosine_distance(query_vector)

        stmt = (
            select(MenuItem, distance.label("distance"))
            .join(MenuEmbedding, MenuEmbedding.item_id == MenuItem.id)
            .where(*filters, MenuEmbedding.model == settings.EMBEDDING_MODEL)
            .order_by(distance)
            .limit(self.top_k)
        )

        with SessionLocal() as db:
            # The HNSW index applies WHERE filters after picking its nearest rows. Iterative
            # scan (pgvector 0.8+) keeps searching until enough rows pass the filters.
            db.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
            results = db.execute(stmt).all()

        return [_item_dict(item, similarity_score=round(1 - float(dist), 4)) for item, dist in results]

    def _search_by_words(self, query: str, filters: list) -> list[dict]:
        """Word search over the same hard-filtered dishes, used when embeddings are unavailable."""
        with SessionLocal() as db:
            items = list(db.scalars(select(MenuItem).where(*filters).order_by(MenuItem.id)))
        return [_item_dict(item, similarity_score=None) for item in rank_by_words(items, query)[: self.top_k]]

    def close(self) -> None:
        self.embedding_service.close()
