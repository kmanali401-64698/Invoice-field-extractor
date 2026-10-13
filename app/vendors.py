"""Appendix M: the six known vendors, and fuzzy matching of printed names to them.

Names are printed inconsistently (upper case, with or without Ltd / Inc / GmbH /
KK, British or American spelling, occasional typos), so matching works on a
normalised form and allows small edit distances.
"""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache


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


# One matcher per canonical name: SequenceMatcher indexes its second string
# once, so reusing it is much cheaper than building a new one per window.
# (Not thread-safe; fine here because the async /extract endpoint runs
# extraction on the single event-loop thread.)
_MATCHERS = {v.name: SequenceMatcher(None, "", _CANON[v.name], autojunk=False) for v in VENDORS}


@lru_cache(maxsize=4096)
def match_line(text: str) -> tuple[Vendor, float] | None:
    """The vendor whose name best matches some run of words in `text`, if
    any scores at least MATCH_THRESHOLD (weaker matches are never used)."""
    tokens = normalise(text)
    best: tuple[Vendor, float] | None = None
    for v in VENDORS:
        target = _CANON[v.name]
        matcher = _MATCHERS[v.name]
        for window in _windows(tokens, _CANON_LEN[v.name]):
            joined = "".join(window)
            if not joined or abs(len(joined) - len(target)) > 4:
                continue
            matcher.set_seq1(joined)
            # ratio() is slow. These two are cheap upper bounds on it: when
            # even they cannot reach the threshold or beat the best so far,
            # ratio() cannot either, so skip it.
            floor = max(MATCH_THRESHOLD, best[1]) if best else MATCH_THRESHOLD
            if matcher.real_quick_ratio() < floor or matcher.quick_ratio() < floor:
                continue
            score = matcher.ratio()
            if score >= MATCH_THRESHOLD and (best is None or score > best[1]):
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


# A name has to match this closely to count as a second supplier, so a fuzzy
# near-miss somewhere on the page does not raise a false alarm.
OTHER_SUPPLIER_THRESHOLD = 0.9


def vendors_named(lines: list[tuple[int, str]]) -> list[str]:
    """Every known vendor the document names, in order of first appearance.

    One invoice names one supplier. Two or more usually means the PDF holds
    several invoices (or is not an invoice at all, e.g. a printed brief).
    """
    names: list[str] = []
    for _, text in lines:
        m = match_line(text)
        if m and m[1] >= OTHER_SUPPLIER_THRESHOLD and m[0].name not in names:
            names.append(m[0].name)
    return names
