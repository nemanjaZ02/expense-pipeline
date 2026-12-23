import json
from pathlib import Path

import pytest

from main import build_results
from models import Document, LineItem
from policy import decide, main_category

LIMITS = json.loads(Path("policy.json").read_text(encoding="utf-8"))


def item(amount, category, alcohol=False, personal=False):
    return LineItem(
        description="Item", amount=amount, category=category, is_alcohol=alcohol, is_personal=personal
    )


def document(*items, **fields):
    values = {
        "vendor": "Shop",
        "document_number": "1/2026",
        "date": "2026-12-01",
        "currency": "EUR",
        "total": sum(i.amount for i in items),
        "items": items,
        "has_clear_purpose": True,
        "matches_claim": True,
        "note": "Something was bought.",
    }
    return Document(**{**values, **fields})


def decision(doc, amount=None, duplicates=()):
    return decide(doc.total if amount is None else amount, doc, duplicates, LIMITS)[0]


@pytest.mark.parametrize(
    "doc, expected",
    [
        (document(item(30, "meal")), "APPROVED"),
        (document(item(30.01, "meal")), "REJECTED"),
        (document(item(80, "meal"), client_name="Beta"), "APPROVED"),
        (document(item(80.01, "meal"), client_name="Beta"), "REJECTED"),
        (document(item(200, "equipment")), "APPROVED"),
        (document(item(200.01, "software")), "MANUAL_REVIEW"),
        (document(item(240, "accommodation"), nights=2), "APPROVED"),
        (document(item(300, "accommodation"), nights=2), "REJECTED"),
        (document(item(110, "accommodation"), item(20, "meal"), nights=1), "APPROVED"),
        (document(item(5, "meal"), item(4, "meal", alcohol=True)), "REJECTED"),
        (document(item(50, "equipment", personal=True)), "REJECTED"),
        (document(item(-20, "equipment")), "MANUAL_REVIEW"),
        (document(item(12, "transport"), transport_type="taxi", time="14:20"), "APPROVED"),
        (document(item(12, "transport"), transport_type="taxi", time="03:10"), "MANUAL_REVIEW"),
        (document(item(30, "transport"), transport_type="public", has_clear_purpose=False), "APPROVED"),
        (document(item(45, "other"), has_clear_purpose=False), "MANUAL_REVIEW"),
        (document(item(10, "equipment"), matches_claim=False), "MANUAL_REVIEW"),
        (document(item(10, "equipment"), total=15), "MANUAL_REVIEW"),
        (document(item(10, "equipment"), currency="USD"), "MANUAL_REVIEW"),
    ],
)
def test_policy_rules(doc, expected):
    assert decision(doc) == expected


def test_amount_mismatch_goes_to_review():
    assert decision(document(item(10, "transport"), transport_type="public"), amount=30) == "MANUAL_REVIEW"


def test_category_with_largest_total_wins():
    doc = document(item(60, "software"), item(50, "equipment"), item(50, "equipment"))
    assert main_category(doc) == "equipment"


def test_duplicates_and_failed_documents():
    doc = document(item(18, "meal"))
    claims = [{"id": str(i), "amount_eur": "18.00"} for i in (1, 2, 3)]
    results = build_results(claims, {"1": doc, "2": doc}, LIMITS)
    assert [row[3] for row in results] == ["MANUAL_REVIEW"] * 3
    assert "claim 2" in results[0][4]
    assert "claim 1" in results[1][4]
