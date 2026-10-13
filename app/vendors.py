"""Appendix M: the six known vendors, and fuzzy matching of printed names to them.

Names are printed inconsistently (upper case, with or without Ltd / Inc / GmbH /
KK, British or American spelling, occasional typos), so matching works on a
normalised form and allows small edit distances.
"""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher


@dataclass(frozen=True)
class Vendor:
    name: str
    country: str
    currency: str
    dayfirst: bool


VENDORS = [
    Vendor("Northwind Traders", "United Kingdom", "GBP", True),
    Vendor("Blue Harbour Logistics", "United Kingdom", "GBP", True),
    Vendor("Kestrel Components", "United States", "USD", False),
    Vendor("Meridian Industrial", "Germany", "EUR", True),
    Vendor("Sakura Precision", "Japan", "JPY", True),
    Vendor("Pinecrest Packaging", "India", "INR", True),
]

# Legal-form suffixes and filler words that vary between printings.
_DROP = {
    "LTD", "LIMITED", "INC", "INCORPORATED", "GMBH", "KK", "CO", "CORP", "CORPORATION",
    "LLC", "PLC", "PVT", "PRIVATE", "THE", "AND", "AG", "KABUSHIKI", "KAISHA", "LLP",
}
# British / American and other known spelling variants, mapped to one form.
_SPELLING = {"HARBOR": "HARBOUR", "INDUSTRIES": "INDUSTRIAL", "INDUSTRIE": "INDUSTRIAL"}


def normalise(text: str) -> list[str]:
    text = text.upper().replace("&", " AND ")
    text = re.sub(r"K\.\s?K\.", "KK", text)
    tokens = re.findall(r"[A-Z0-9]+", text)
    return [_SPELLING.get(t, t) for t in tokens if t not in _DROP]


_CANON = {v.name: "".join(normalise(v.name)) for v in VENDORS}
_CANON_LEN = {v.name: len(normalise(v.name)) for v in VENDORS}

# Below this similarity a name is treated as some other company.
MATCH_THRESHOLD = 0.82


@dataclass
class VendorMatch:
    vendor: Vendor
    score: float  # 0..1 string similarity of the best window
    line_index: int
    printed: str


def _windows(tokens: list[str], n: int):
    for size in {n - 1, n, n + 1} - {0}:
        for i in range(0, max(0, len(tokens) - size) + 1):
            yield tokens[i : i + size]


def match_line(text: str) -> tuple[Vendor, float] | None:
    tokens = normalise(text)
    best: tuple[Vendor, float] | None = None
    for v in VENDORS:
        target = _CANON[v.name]
        for window in _windows(tokens, _CANON_LEN[v.name]):
            joined = "".join(window)
            if not joined or abs(len(joined) - len(target)) > 4:
                continue
            score = SequenceMatcher(None, joined, target).ratio()
            if best is None or score > best[1]:
                best = (v, score)
    return best


def find_vendor(lines: list[tuple[int, str]]) -> VendorMatch | None:
    """Best match over all lines. Earlier lines win ties: the sender is normally
    printed at the top, and a later mention (e.g. in notes) is weaker evidence."""
    best: VendorMatch | None = None
    for index, text in lines:
        m = match_line(text)
        if m is None or m[1] < MATCH_THRESHOLD:
            continue
        if best is None or m[1] > best.score + 0.02:
            best = VendorMatch(m[0], m[1], index, text)
    return best
