"""Tests for multi-cafe Excel ingestion, diet inference, embedding hash, and scoping."""
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4
import pandas as pd
import pytest
from app.database.models import Cart, ChatSession, MenuItem
from app.llm.models import ChatReply
from app.llm.nodes.user_input_node import build_response_generation_node
from app.errors.cart_error import CartValidationError
from app.services import cart_service
from app.services.diet_inference import DietBatchResponse, DietItemClassification, infer_diet_batch
from app.services.menu_ingestion import parse_cafe_workbook
from app.services.menu_service import calculate_content_hash


def _write_xlsx(path: Path, cafe_rows: list[dict], menu_rows: list[dict]) -> None:
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        pd.DataFrame(cafe_rows).to_excel(writer, sheet_name="Cafe", index=False)
        pd.DataFrame(menu_rows).to_excel(writer, sheet_name="Menu", index=False)
        pd.DataFrame([{"col": "doc"}]).to_excel(writer, sheet_name="Column Guide", index=False)


def test_parse_valid_and_bad_workbooks(tmp_path: Path):
    good = tmp_path / "good.xlsx"
    _write_xlsx(
        good,
        [{"cafe_id": "CAFE001", "cafe_name": "Juniper", "tagline": "Cozy", "cuisine": "Global", "location": "BLR"}],
        [{"cafe_id": "CAFE001", "cafe_name": "Juniper", "name": "Idli", "description": "Steamed idli with ghee", "price": 80, "category": "Tiffin", "allergens": None, "is_available": True, "url": "https://img/1.jpg"}],
    )
    cafe, items, warnings = parse_cafe_workbook(good)
    assert cafe["cafe_id"] == "CAFE001"
    assert items[0]["allergens"] is None  # Blank allergens stored as null, never "allergen free"
    assert len(warnings) == 1 and "ghee" in warnings[0]

    bad = tmp_path / "bad.xlsx"
    _write_xlsx(
        bad,
        [{"cafe_id": "CAFE001", "cafe_name": "Juniper", "tagline": "", "cuisine": "", "location": ""}],
        [{"cafe_id": "CAFE002", "cafe_name": "Juniper", "name": "Idli", "description": "Steamed", "price": 0, "category": "Tiffin", "allergens": None, "is_available": "maybe", "url": None}],
    )
    with pytest.raises(ValueError, match="bad.xlsx row 2"):
        parse_cafe_workbook(bad)


def test_diet_inference_and_fallback():
    fake_llm = MagicMock()
    fake_llm.with_structured_output.return_value.invoke.return_value = DietBatchResponse(
        results=[
            DietItemClassification(index=0, name="Paneer", diet_label="veg", reason="paneer"),
            DietItemClassification(index=1, name="chicken", diet_label="non_veg", reason="chicken"),
            DietItemClassification(index=2, name="Toast", diet_label="egg", reason="boiled egg"),
            DietItemClassification(index=3, name="Special", diet_label="unclear", reason="not specified"),
        ]
    )
    items = [{"name": n, "description": d} for n, d in [("Paneer", "Paneer"), ("Chicken", "Chicken"), ("Toast", "Boiled egg"), ("Special", "House special")]]
    assert [r[0] for r in infer_diet_batch(items, fake_llm)] == ["veg", "non_veg", "egg", "unclear"]

    # A result whose name doesn't match the dish at its index is dropped, not applied to the wrong dish.
    fake_llm.with_structured_output.return_value.invoke.return_value = DietBatchResponse(
        results=[
            DietItemClassification(index=0, name="Chicken", diet_label="non_veg", reason="chicken"),
            DietItemClassification(index=1, name="Chicken", diet_label="non_veg", reason="chicken"),
        ]
    )
    assert infer_diet_batch(items, fake_llm)[:2] == [("unclear", "Not specified in description"), ("non_veg", "chicken")]

    # LLM failure falls back to unclear
    fake_llm.with_structured_output.return_value.invoke.side_effect = RuntimeError("timeout")
    assert [r[0] for r in infer_diet_batch(items, fake_llm)] == ["unclear"] * 4


def test_content_hash_ignores_price_and_changes_on_description():
    base = {"name": "Idli", "category": "Tiffin", "description": "Steamed rice cake", "price": Decimal("79.00"), "allergens": None}
    same_desc_diff_price = {**base, "price": Decimal("99.00")}
    diff_desc = {**base, "description": "Steamed rice cake with ghee"}
    assert calculate_content_hash(base) == calculate_content_hash(same_desc_diff_price)
    assert calculate_content_hash(base) != calculate_content_hash(diff_desc)


def test_cross_cafe_cart_rejection():
    sid = uuid4()
    db = MagicMock()
    db.get.side_effect = lambda model, id_: (
        MenuItem(id=10, cafe_id="CAFE002", name="Dosa", price=Decimal("100.00"), is_available=True, deleted_at=None)
        if model is MenuItem else Cart(session_id=sid, state={"lines": []}, version=1)
    )
    db.execute.return_value.scalar_one_or_none.return_value = ChatSession(id=sid, cafe_id="CAFE001", status="active", last_active=datetime.now(timezone.utc))
    with pytest.raises(CartValidationError, match="does not belong to this cafe"):
        cart_service.add_item(db, sid, item_id=10, quantity=1, special_request=None, expected_version=1)


def test_jit_dietary_question_only_when_labels_differ():
    fake_llm = MagicMock()
    fake_llm.with_structured_output.return_value.invoke.return_value = ChatReply(reply="Here are some options.")
    node = build_response_generation_node(fake_llm)

    all_veg = node({"user_query": "idli", "intent": "recommendation", "cafe_name": "Filter & Flame", "retrieved_items": [{"name": "Idli", "diet_label": "veg"}, {"name": "Dosa", "diet_label": "veg"}]})
    assert all_veg["options"] is None

    mixed = node({"user_query": "mains", "intent": "recommendation", "cafe_name": "Juniper", "retrieved_items": [{"name": "Idli", "diet_label": "veg"}, {"name": "Chicken", "diet_label": "non_veg"}]})
    assert mixed["options"]["key"] == "dietary"


def test_ingest_idempotent_missing_unavailable_and_same_name_two_cafes(tmp_path: Path):
    from scripts.ingest_menu import ingest_file
    from app.database.models import Cafe
    from app.services.menu_service import calculate_content_hash

    c1_xlsx = tmp_path / "c1.xlsx"
    _write_xlsx(
        c1_xlsx,
        [{"cafe_id": "CAFE001", "cafe_name": "Juniper", "tagline": "", "cuisine": "", "location": ""}],
        [{"cafe_id": "CAFE001", "cafe_name": "Juniper", "name": "Filter Coffee", "description": "Hot coffee", "price": 90, "category": "Drinks", "allergens": "Milk", "is_available": True, "url": ""}],
    )
    existing_coffee = MenuItem(
        cafe_id="CAFE001", name="Filter Coffee", description="Hot coffee", price=Decimal("90"), category="Drinks",
        allergens=["milk"], is_available=True, image_url=None,
        content_hash=calculate_content_hash({"name": "Filter Coffee", "category": "Drinks", "description": "Hot coffee", "allergens": ["milk"]}),
    )
    missing_tea = MenuItem(cafe_id="CAFE001", name="Old Tea", description="Tea", price=Decimal("50"), category="Drinks", is_available=True, content_hash="h")
    db = MagicMock()
    db.get.return_value = Cafe(cafe_id="CAFE001", name="Juniper")
    db.scalars.return_value.all.return_value = [existing_coffee, missing_tea]

    stats = ingest_file(c1_xlsx, db, llm=None, dry_run=False)
    assert stats["unchanged"] == 1
    assert stats["unavailable"] == 1
    assert missing_tea.is_available is False  # Missing item marked unavailable, not deleted

    # Same dish name in CAFE002 is parsed independently without collision
    c2_xlsx = tmp_path / "c2.xlsx"
    _write_xlsx(
        c2_xlsx,
        [{"cafe_id": "CAFE002", "cafe_name": "Filter & Flame", "tagline": "", "cuisine": "", "location": ""}],
        [{"cafe_id": "CAFE002", "cafe_name": "Filter & Flame", "name": "Filter Coffee", "description": "South Indian filter coffee", "price": 60, "category": "Drinks", "allergens": "Milk", "is_available": True, "url": ""}],
    )
    cafe2, items2, _ = parse_cafe_workbook(c2_xlsx)
    assert cafe2["cafe_id"] == "CAFE002" and items2[0]["name"] == "Filter Coffee"


def test_ingest_keeps_the_old_embedding_when_dish_text_changes(tmp_path: Path):
    from scripts.ingest_menu import ingest_file
    from app.database.models import Cafe
    from app.database.models.menu import MenuEmbedding

    xlsx = tmp_path / "c1.xlsx"
    _write_xlsx(
        xlsx,
        [{"cafe_id": "CAFE001", "cafe_name": "Juniper", "tagline": "", "cuisine": "", "location": ""}],
        [{"cafe_id": "CAFE001", "cafe_name": "Juniper", "name": "Filter Coffee", "description": "New roast", "price": 90, "category": "Drinks", "allergens": "Milk", "is_available": True, "url": ""}],
    )
    coffee = MenuItem(cafe_id="CAFE001", name="Filter Coffee", description="Hot coffee", price=Decimal("90"),
                      category="Drinks", allergens=["milk"], is_available=True, content_hash="old")
    coffee.embedding = MenuEmbedding(embedded_text="old", model="m", embedding=[0.1])
    db = MagicMock()
    db.get.return_value = Cafe(cafe_id="CAFE001", name="Juniper")
    db.scalars.return_value.all.return_value = [coffee]
    db.execute.return_value.all.return_value = [(coffee, coffee.embedding)]

    stats = ingest_file(xlsx, db, llm=None, dry_run=False)

    # Deleting it would hide the dish from search until embeddings are regenerated.
    db.delete.assert_not_called()
    assert stats["needs_embedding"] == 1
