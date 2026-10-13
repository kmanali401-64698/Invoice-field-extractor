"""The scorer in scripts/evaluate.py: missing ground truth is never a success."""

from scripts.evaluate import score

FULL = {"vendor": "Northwind Traders", "invoice_number": "NW-1", "invoice_date": "2026-09-03",
        "due_date": None, "currency": "GBP", "subtotal": 100.0, "tax": 20.0, "total": 120.0}


def test_all_eight_fields_are_scored_when_ground_truth_has_them():
    assert score(FULL, FULL) == dict.fromkeys(FULL, True)


def test_field_missing_from_ground_truth_is_not_scored_as_correct():
    # The extractor found no due date and the label file says nothing about it:
    # that is "not scored", not a match.
    expected = {k: v for k, v in FULL.items() if k != "due_date"}
    result = score(FULL, expected)
    assert "due_date" not in result
    assert len(result) == 7


def test_explicit_null_in_ground_truth_is_scored():
    assert score(FULL, FULL)["due_date"] is True
    assert score({**FULL, "due_date": "2026-10-03"}, FULL)["due_date"] is False


def test_amounts_compare_to_two_decimals_and_null_is_not_zero():
    assert score({**FULL, "total": 120.004}, FULL)["total"] is True
    assert score({**FULL, "tax": None}, {**FULL, "tax": 0.0})["tax"] is False
