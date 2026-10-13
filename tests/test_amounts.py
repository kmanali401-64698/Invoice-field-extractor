from decimal import Decimal

import pytest

from app.amounts import count_currencies, find_amounts, parse_number


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("433.92", "433.92"),
        ("1,234.56", "1234.56"),
        ("1.234,56", "1234.56"),  # German
        ("1,23,456.00", "123456.00"),  # Indian grouping
        ("45,000", "45000"),  # JPY, no decimals
        ("1.469,06", "1469.06"),
        ("12000", "12000"),
        ("0,5", "0.5"),
    ],
)
def test_parse_number(raw, expected):
    assert parse_number(raw) == Decimal(expected)


def test_find_amounts_skips_percentages_and_takes_positions():
    assert [v for _, v in find_amounts("VAT 20%   72.32")] == [Decimal("72.32")]
    assert [v for _, v in find_amounts("Sales tax 7.25% 16.37")] == [Decimal("16.37")]
    assert [v for _, v in find_amounts("MwSt. 19 %  234,56 €")] == [Decimal("234.56")]


@pytest.mark.parametrize(
    "text", ["GBP 433.92", "GBP433.92", "£433.92", "433.92 GBP", "Rs.14,160.00", "₹1,45,140.00", "$ 242.17"]
)
def test_currency_next_to_number(text):
    assert find_amounts(text)[-1][1] in (Decimal("433.92"), Decimal("14160.00"), Decimal("145140.00"), Decimal("242.17"))


def test_part_numbers_inside_words_are_not_amounts():
    assert find_amounts("x10") == []
    assert find_amounts("SUS303") == []


@pytest.mark.parametrize(
    ("text", "code"),
    [("Amount Due GBP 433.92", "GBP"), ("Balance Due $ 242.17", "USD"), ("1.469,06 €", "EUR"),
     ("¥216,700", "JPY"), ("Rs. 14,160", "INR"), ("₹ 500", "INR"), ("Total (INR) 100", "INR")],
)
def test_currency_markers(text, code):
    assert list(count_currencies(text)) == [code]


def test_no_currency_in_plain_text():
    assert count_currencies("Bearing kit 6204-2RS 145.00") == {}


# --- P20: ordinary space as thousands separator -------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Gesamtbetrag EUR 1 234,56", "1234.56"),  # the reported failure
        ("1 234 567,89 €", "1234567.89"),
        ("Total -1 234,56", "-1234.56"),  # negative (credit) amount
        ("1\u00a0234,56", "1234.56"),  # no-break space still works
        ("1\u202f234,56", "1234.56"),  # narrow no-break space still works
        ("1,234.56", "1234.56"),
        ("1.234,56", "1234.56"),
        ("1,23,456.00", "123456.00"),
        ("¥45,000", "45000"),
    ],
)
def test_amount_formats_including_space_grouping(text, expected):
    assert find_amounts(text)[-1][1] == Decimal(expected)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Qty 12 18.50", ["12", "18.50"]),  # a quantity and a price stay two numbers
        ("12 185.00", ["12", "185.00"]),
        ("1 23,45", ["1", "23.45"]),  # middle group is not three digits: not grouping
        ("1 234.56", ["1", "234.56"]),  # space grouping is only accepted with a decimal comma
    ],
)
def test_space_grouping_does_not_merge_unrelated_numbers(text, expected):
    assert [str(v) for _, v in find_amounts(text)] == expected


@pytest.mark.parametrize("text", ["within 30 days", "Net 30 days", "15 Tage", "in 2 weeks", "3 business days"])
def test_durations_are_not_amounts(text):
    assert find_amounts(text) == []


@pytest.mark.parametrize("raw", ["1,2,3", "12.3.4.5", "abc", ""])
def test_malformed_numbers_are_rejected(raw):
    assert parse_number(raw) is None
