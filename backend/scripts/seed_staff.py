"""Create one staff login per cafe for the staff portal.

Usernames come from the cafe name (e.g. "Juniper & Grain Cafe" -> "junipergrain.staff").
Each new account gets its own random password, printed once so the operator can hand it over;
nothing is stored except the password hash. Existing accounts are left alone.

    python -m scripts.seed_staff
    python -m scripts.seed_staff --password "<one password for every new account>"
"""
import argparse
import re
import secrets
from sqlalchemy import select
from app.core.security import hash_password
from app.database.connection import SessionLocal
from app.database.models import Cafe, StaffUser

# Words that make a username longer without making it clearer.
_FILLER_WORDS = {"the", "and", "cafe", "café", "&"}

# Short, easy-to-say words for human-friendly passwords (combined with digits and a symbol).
_WORDS = (
    "Amber", "Basil", "Cedar", "Cinnamon", "Clove", "Copper", "Crumb", "Ember", "Fennel", "Ginger",
    "Harbor", "Honey", "Indigo", "Juniper", "Kettle", "Lantern", "Maple", "Meadow", "Nutmeg", "Olive",
    "Pepper", "Quartz", "Saffron", "Sesame", "Sorrel", "Tamarind", "Thyme", "Velvet", "Walnut", "Willow",
)
_SYMBOLS = "!@#$%&*?"


def staff_username(cafe_name: str) -> str:
    """Readable lowercase login for a cafe, e.g. "Filter & Flame" -> "filterflame.staff"."""
    words = re.findall(r"[a-z0-9]+", cafe_name.lower().replace("&", " "))
    kept = [w for w in words if w not in _FILLER_WORDS] or words
    return f"{''.join(kept)}.staff"


def generate_password() -> str:
    """Human-looking password from a secure random source, e.g. "Copper-Saffron4721!"."""
    first, second = secrets.choice(_WORDS), secrets.choice(_WORDS)
    return f"{first}-{second}{secrets.randbelow(9000) + 1000}{secrets.choice(_SYMBOLS)}"


def seed_all_cafes(password: str | None = None) -> None:
    """Create a staff account for every cafe that doesn't have this username yet."""
    with SessionLocal() as db:
        taken = set(db.scalars(select(StaffUser.username)).all())
        for cafe in db.scalars(select(Cafe).order_by(Cafe.cafe_id)).all():
            username = staff_username(cafe.name)
            if username in taken:
                existing = db.scalar(select(StaffUser).where(StaffUser.username == username))
                if existing is not None and existing.cafe_id == cafe.cafe_id:
                    continue  # this cafe already has its login
                username = f"{username.removesuffix('.staff')}{cafe.cafe_id[-3:]}.staff"
                if username in taken:
                    continue
            acct_password = password if password is not None else generate_password()
            db.add(StaffUser(cafe_id=cafe.cafe_id, username=username, password_hash=hash_password(acct_password)))
            taken.add(username)
            if password is None:
                # Shown once so the operator can hand it to the cafe; only the hash is stored.
                print(f"Created {username} for {cafe.cafe_id} ({cafe.name}) password={acct_password}")
            else:
                print(f"Created {username} for {cafe.cafe_id} ({cafe.name})")
        db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create one staff login per cafe.")
    parser.add_argument("--password", default=None, help="Password for every new account (random per account if omitted).")
    args = parser.parse_args()
    seed_all_cafes(password=args.password)
