"""Today's specials: a daily pick from the cafe's own available dishes.

The menu files do not mark specials, so the pick is made from the date. Everyone in a cafe
sees the same dishes all day, and only dishes that are on the menu and available are used.
"""
import hashlib
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.models import MenuItem
from app.llm.retrieval import build_menu_filters


def pick_specials(items: list[dict], day: date, count: int) -> list[dict]:
    """Shuffle by date, then take one dish per category before repeating a category."""
    shuffled = sorted(
        items, key=lambda i: hashlib.sha256(f"{day.isoformat()}:{i['id']}".encode()).hexdigest()
    )
    seen: set[str | None] = set()
    first_of_category, others = [], []
    for item in shuffled:
        (others if item["category"] in seen else first_of_category).append(item)
        seen.add(item["category"])
    return (first_of_category + others)[:count]


def todays_specials(
    db: Session, cafe_id: str, dietary_preference: str = "no_preference", allergens: list[str] | None = None
) -> list[dict]:
    """Specials of one cafe that fit the customer's saved diet and allergies."""
    day = db.scalar(select(func.date(func.timezone(settings.CAFE_TIMEZONE, func.now()))))
    rows = db.execute(
        select(
            MenuItem.id, MenuItem.name, MenuItem.description, MenuItem.price, MenuItem.category,
            MenuItem.image_url, MenuItem.diet_label, MenuItem.allergens,
        ).where(*build_menu_filters(cafe_id, dietary_preference, allergens))
    ).all()
    return pick_specials([dict(row._mapping) for row in rows], day, settings.SPECIALS_COUNT)
