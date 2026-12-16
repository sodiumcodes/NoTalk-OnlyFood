"""One-off correction of diet labels/reasons that the ingestion LLM got wrong (menu audit, Dec 2026).

Some batches paired one dish's reason with another dish (e.g. Margherita Pizza got the BBQ Veg
Burger's "vegetable patty" reason); a few labels contradicted the dish. The ingestion code now
rejects such mismatches, but rows already in a database keep the bad values until fixed here.

Only rows staff haven't reviewed are touched (diet_label still inferred), and they stay in the
Needs Review queue so staff confirm the correction. Safe to run more than once.

    python -m scripts.fix_menu_diet_data --dry-run
    python -m scripts.fix_menu_diet_data
"""
import argparse
from sqlalchemy import select
from app.database.connection import SessionLocal
from app.database.models import MenuItem

# (cafe_id, dish name) -> (diet_label, diet_reason)
CORRECTIONS: dict[tuple[str, str], tuple[str, str]] = {
    ("CAFE001", "Margherita Pizza"): (
        "veg", "Tomato, mozzarella and fresh basil; cheese is dairy, no meat or egg."),
    ("CAFE001", "Quinoa Garden Bowl"): (
        "veg", "Quinoa, roasted vegetables and lemon herb dressing; no meat or egg."),
    ("CAFE001", "Spinach Corn Melt"): (
        "veg", "Spinach, sweet corn and cheese; cheese is dairy, no meat or egg."),
    ("CAFE001", "Falafel Hummus Wrap"): (
        "veg", "Chickpea falafel, hummus and salad; no meat or egg."),
    ("CAFE001", "Pesto Penne"): (
        "veg", "Basil pesto with parmesan; dairy, no meat or egg."),
    ("CAFE001", "Classic Caesar Salad"): (
        "unclear", "Creamy Caesar dressing contains egg (listed in allergens), and classic Caesar "
        "dressing often has anchovy too; confirm with the kitchen."),
    ("CAFE001", "Jalapeno Cheese Poppers"): (
        "unclear", "Cheese and jalapeno filling; the allergens don't list egg and the description "
        "doesn't say what the crisp coating is made with; confirm with the kitchen."),
    ("CAFE004", "Matcha Latte"): (
        "veg", "Matcha with steamed milk; dairy only, no meat or egg."),
    ("CAFE004", "Mango Iced Tea"): (
        "veg", "Black tea with mango and lemon; no animal ingredients."),
}


def apply_corrections(db, dry_run: bool = False) -> list[str]:
    report: list[str] = []
    for (cafe_id, name), (label, reason) in CORRECTIONS.items():
        item = db.scalar(select(MenuItem).where(
            MenuItem.cafe_id == cafe_id, MenuItem.name == name, MenuItem.deleted_at.is_(None)))
        if item is None:
            report.append(f"skip   {cafe_id} {name}: not found")
            continue
        if "diet_label" not in (item.inferred_fields or []):
            report.append(f"skip   {cafe_id} {name}: already reviewed by staff")
            continue
        if (item.diet_label, item.diet_reason) == (label, reason):
            report.append(f"ok     {cafe_id} {name}: already correct")
            continue
        report.append(f"fix    {cafe_id} {name}: {item.diet_label} -> {label}; reason was {item.diet_reason!r}")
        if not dry_run:
            item.diet_label, item.diet_reason = label, reason
            item.needs_review = True  # staff still confirm it in the review queue
    if not dry_run:
        db.commit()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fix known wrong diet labels/reasons from ingestion.")
    parser.add_argument("--dry-run", action="store_true", help="Show what would change without saving.")
    args = parser.parse_args()
    with SessionLocal() as session:
        for line in apply_corrections(session, dry_run=args.dry_run):
            print(line)
