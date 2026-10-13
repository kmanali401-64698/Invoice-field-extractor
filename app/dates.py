"""Date parsing that knows when it is guessing.

`parse_date` returns every reading a string allows. "2026-09-03" or
"3 September 2026" has one; "03/09/2026" has two (3 Sep or 9 Mar). The caller
picks between them using the vendor's country, and warns when it had to.
"""

import re
from dataclasses import dataclass
from datetime import date

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
    # German spellings that differ from English
    "januar": 1, "februar": 2, "märz": 3, "maerz": 3, "mär": 3, "mai": 5,
    "juni": 6, "juli": 7, "okt": 10, "oktober": 10, "dez": 12, "dezember": 12,
}
_MONTH_RE = "|".join(sorted(MONTHS, key=len, reverse=True))


@dataclass
class ParsedDate:
    raw: str
    # One reading, or for an ambiguous numeric date [day-first, month-first].
    readings: list[date]

    @property
    def ambiguous(self) -> bool:
        return len(self.readings) == 2

    def pick(self, dayfirst: bool) -> date:
        if self.ambiguous:
            return self.readings[0] if dayfirst else self.readings[1]
        return self.readings[0]


def _year(y: str) -> int:
    return 2000 + int(y) if len(y) == 2 else int(y)


def _safe(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d) if 1990 <= y <= 2100 else None
    except ValueError:
        return None


_PATTERNS = [
    # 2026-09-03, 2026/09/03, 2026.09.03: year first is always year-month-day
    ("ymd", re.compile(r"(?<!\d)(\d{4})\s?[-/.]\s?(\d{1,2})\s?[-/.]\s?(\d{1,2})(?!\d)")),
    # 2026年9月3日
    ("ymd", re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")),
    # 3 September 2026, 3rd Sept. 2026, 03-Sep-2026, 3. September 2026, 03 Sep 26
    ("dMy", re.compile(
        rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?\.?[\s\-/]*({_MONTH_RE})\.?,?[\s\-/]*(\d{{4}}|\d{{2}})(?!\d)",
        re.IGNORECASE)),
    # September 3, 2026; Sep 3rd 2026
    ("Mdy", re.compile(
        rf"(?<![a-zA-Z])({_MONTH_RE})\.?\s*(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})(?!\d)",
        re.IGNORECASE)),
    # 03/09/2026, 9/3/26, 03.09.2026, 03-09-2026
    ("num", re.compile(r"(?<![\d.])(\d{1,2})\s?([/.\-])\s?(\d{1,2})\s?\2\s?(\d{4}|\d{2})(?![\d])")),
]


def _interpret(kind: str, m: re.Match) -> ParsedDate | None:
    raw = m.group(0).strip()
    if kind == "ymd":
        d = _safe(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    elif kind == "dMy":
        d = _safe(_year(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
    elif kind == "Mdy":
        d = _safe(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))
    else:
        a, b, y = int(m.group(1)), int(m.group(3)), _year(m.group(4))
        day_first, month_first = _safe(y, b, a), _safe(y, a, b)
        if day_first and month_first and day_first != month_first:
            return ParsedDate(raw, [day_first, month_first])
        d = day_first or month_first
    return ParsedDate(raw, [d]) if d else None


def find_dates(text: str) -> list[tuple[int, int, ParsedDate]]:
    """Every date in `text` as (start, end, parsed), left to right, non-overlapping."""
    out: list[tuple[int, int, ParsedDate]] = []
    for kind, pattern in _PATTERNS:
        for m in pattern.finditer(text):
            if any(s < m.end() and m.start() < e for s, e, _ in out):
                continue
            parsed = _interpret(kind, m)
            if parsed:
                out.append((m.start(), m.end(), parsed))
    return sorted(out, key=lambda x: x[0])


def parse_date(text: str) -> ParsedDate | None:
    """The first date in `text`, with all its possible readings."""
    found = find_dates(text)
    return found[0][2] if found else None
