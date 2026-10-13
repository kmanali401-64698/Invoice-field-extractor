from datetime import date

import pytest

from app.dates import parse_date


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-09-03", date(2026, 9, 3)),
        ("2026.09.03", date(2026, 9, 3)),  # Japanese style, year first
        ("2026/9/3", date(2026, 9, 3)),
        ("2026年9月3日", date(2026, 9, 3)),
        ("3 September 2026", date(2026, 9, 3)),
        ("3rd Sept. 2026", date(2026, 9, 3)),
        ("03-Sep-2026", date(2026, 9, 3)),
        ("September 3, 2026", date(2026, 9, 3)),
        ("Sep 3rd 2026", date(2026, 9, 3)),
        ("3. Oktober 2026", date(2026, 10, 3)),  # German month name
        ("25/09/2026", date(2026, 9, 25)),  # day > 12: only one reading
        ("09/25/2026", date(2026, 9, 25)),
        ("Dated   9/3/26", None),  # ambiguous: checked below
    ],
)
def test_single_reading_formats(text, expected):
    parsed = parse_date(text)
    assert parsed is not None
    if expected:
        assert not parsed.ambiguous
        assert parsed.pick(dayfirst=True) == expected


def test_ambiguous_numeric_date_has_both_readings():
    parsed = parse_date("03/09/2026")
    assert parsed.ambiguous
    assert parsed.pick(dayfirst=True) == date(2026, 9, 3)  # UK, DE, JP, IN
    assert parsed.pick(dayfirst=False) == date(2026, 3, 9)  # US


def test_two_digit_year_and_dots():
    assert parse_date("9/3/26").pick(dayfirst=False) == date(2026, 9, 3)
    assert parse_date("03.09.26").pick(dayfirst=True) == date(2026, 9, 3)


def test_same_day_and_month_is_not_ambiguous():
    assert not parse_date("05/05/2026").ambiguous


@pytest.mark.parametrize("text", ["31/31/2026", "Invoice NW-1042", "Qty 12 18.50", "VAT 20%"])
def test_non_dates_are_rejected(text):
    assert parse_date(text) is None
