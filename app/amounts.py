"""Money: finding amounts in text, parsing them, and detecting the currency.

Number formats seen on invoices from these countries:
  1,234.56 (UK, US, JP)   1.234,56 (DE)   1,23,456.00 (IN)   45,000 / 45000 (JPY)
"""

import re
from decimal import Decimal, InvalidOperation

# A number with optional thousands separators (comma, dot, apostrophe, narrow
# or no-break space) and an optional 1-2 digit decimal part.
#
# An ordinary space is also accepted as a thousands separator ("1 234,56"),
# but only in that European shape: groups of exactly three digits and a
# decimal comma. A looser rule would merge separate numbers such as a
# quantity and a price ("12 18.50") into one.
_NUMBER = re.compile(
    r"(?<![\w,])(?<!\d\.)"
    r"(-?\d{1,3}(?: \d{3})+,\d{2}"
    r"|-?\d{1,3}(?:[,.'  ]\d{2,3})+(?:[.,]\d{1,2})?|-?\d+(?:[.,]\d{1,2})?)"
    r"(?![\d%]|\.\d|,\d)"
)

# A count of days, weeks or months ("within 30 days") is not money.
_DURATION = re.compile(r"\s*(?:business\s+|working\s+)?(?:days?|weeks?|months?|tage[n]?|wochen|日)\b", re.IGNORECASE)


def parse_number(raw: str) -> Decimal | None:
    """'1,234.56' / '1.234,56' / '1,23,456' -> Decimal.

    A lone separator followed by exactly three digits ('1,234', '1.234') is a
    thousands separator; followed by one or two digits it is the decimal point.
    """
    s = re.sub(r"[\s'  ]", "", raw)
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        thou = "." if dec == "," else ","
        s = s.replace(thou, "").replace(dec, ".")
    elif "," in s or "." in s:
        sep = "," if "," in s else "."
        parts = s.split(sep)
        if len(parts) == 2 and len(parts[1]) in (1, 2):
            s = parts[0] + "." + parts[1]
        elif all(len(p) in (2, 3) for p in parts[1:]):
            # 1,234 / 1.234.567 / Indian 1,23,456
            s = "".join(parts)
        else:
            return None
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


_GLUED_CODE = re.compile(r"\b(GBP|USD|EUR|JPY|INR|Rs\.?|US\$)(?=\d)")


def find_amounts(text: str) -> list[tuple[int, Decimal]]:
    """Amounts in `text` with their positions.

    Percentages ('20%') and durations ('30 days') are skipped.
    """
    # "GBP433.92": separate the code so the number is not read as part of a word.
    text = _GLUED_CODE.sub(lambda m: m.group(1) + " ", text)
    out = []
    for m in _NUMBER.finditer(text):
        if text[m.end() : m.end() + 2].lstrip().startswith("%"):
            continue
        if _DURATION.match(text, m.end()):
            continue
        value = parse_number(m.group(1))
        if value is not None:
            out.append((m.start(), value))
    return out


# Currency markers. Codes are the strongest signal; '$' alone is taken as USD
# because USD is the only dollar currency in scope.
CURRENCY_MARKERS = [
    ("GBP", r"\bGBP\b|£|\bpounds?\s+sterling\b"),
    ("USD", r"\bUSD\b|US\$|\$"),
    ("EUR", r"\bEUR\b|€|\beuros?\b"),
    ("JPY", r"\bJPY\b|¥|￥|円|\byen\b"),
    ("INR", r"\bINR\b|₹|\bRs\.?(?=\s?\d|\s|$)|\brupees?\b"),
]
_CURRENCY_RES = [(code, re.compile(p, re.IGNORECASE)) for code, p in CURRENCY_MARKERS]
_CODES = re.compile(r"\b(GBP|USD|EUR|JPY|INR)\b")


def count_currencies(text: str) -> dict[str, int]:
    """How often each in-scope currency is marked in `text`."""
    counts = {code: len(rx.findall(text)) for code, rx in _CURRENCY_RES}
    return {code: n for code, n in counts.items() if n}


def has_code(text: str) -> bool:
    """True when an ISO code (not just a symbol) is printed."""
    return bool(_CODES.search(text))
