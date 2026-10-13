"""Document -> the eight fields, a confidence for each, and warnings.

How a value is found for a label (see labels.py):
  1. text after the label in the same cell   "Invoice No: NW-1042"
  2. the next cell(s) on the same line        "Subtotal        361.60"
  3. the cell below it                        a row of labels over a row of values
Every hit becomes a Candidate with a score (label weight x where the value
was found). Amounts are then chosen jointly: the subtotal / tax / total
combination that adds up gets a bonus, which is how a line-item column
headed "Total" loses to the real total.
"""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from itertools import product
from typing import Any

from app import amounts as money
from app.dates import ParsedDate, find_dates, parse_date
from app.doctype import INVOICE, classify
from app.labels import find_labels
from app.layout import Cell, Document, Line
from app.vendors import Vendor, find_vendor, vendors_named

FIELDS = ["vendor", "invoice_number", "invoice_date", "due_date", "currency", "subtotal", "tax", "total"]
CENT = Decimal("0.01")

# Where the value sat relative to its label.
SAME_CELL, RIGHT, BELOW = 1.0, 0.95, 0.75


@dataclass
class Candidate:
    value: Any
    score: float
    line: int
    label: str = ""
    raw: str = ""
    # Where the value itself is printed: (line, x of its cell). Two candidates
    # with the same position are the same printed number. For a summed tax,
    # `pos` is the first part and `end` the last.
    pos: tuple[int, float] | None = None
    end: tuple[int, float] | None = None


@dataclass
class Result:
    values: dict[str, Any] = field(default_factory=lambda: dict.fromkeys(FIELDS))
    confidence: dict[str, float] = field(default_factory=lambda: dict.fromkeys(FIELDS, 0.0))
    warnings: list[str] = field(default_factory=list)

    def as_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for name in FIELDS:
            v = self.values[name]
            if isinstance(v, Decimal):
                v = float(v.quantize(CENT))
            elif isinstance(v, date):
                v = v.isoformat()
            out[name] = v
        out["confidence"] = {k: round(max(0.0, min(1.0, v)), 2) for k, v in self.confidence.items()}
        out["warnings"] = list(dict.fromkeys(self.warnings))  # drop repeats, keep order
        return out


# ---------------------------------------------------------------- value parsers

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-/_.]*")
_ID_NOISE = re.compile(r"^(?:no|nr|number|num|#|ref|reference|n°|nº)\.?$", re.IGNORECASE)


def parse_id(text: str) -> str | None:
    """First token that looks like an invoice number: has a digit, is not a date."""
    for m in _ID.finditer(text):
        token = m.group().rstrip(".-/")
        if _ID_NOISE.match(token):
            continue
        if not re.search(r"\d", token) or len(token) > 30:
            return None
        if parse_date(token) and len(re.sub(r"\D", "", token)) >= 4 and re.fullmatch(r"[\d/.\-]+", token):
            return None
        return token
    return None


def parse_money(text: str) -> Decimal | None:
    # A date next to a money label ("Please pay by 30/11/2026") holds numbers
    # that are not amounts, so blank dates out before looking for one.
    for start, end, _ in reversed(find_dates(text)):
        text = text[:start] + " " * (end - start) + text[end:]
    found = money.find_amounts(text)
    # The amount is normally the rightmost number ("VAT 20% on 361.60  72.32").
    return found[-1][1] if found else None


_PARSERS = {
    "invoice_number": parse_id,
    "invoice_date": parse_date,
    "due_date": parse_date,
    "subtotal": parse_money,
    "tax": parse_money,
    "total": parse_money,
    "terms": lambda text: parse_terms(text),  # defined further down
}


# ---------------------------------------------------------------- candidates


MONEY = ("subtotal", "tax", "total")
_DATE_SHAPE = re.compile(r"\b\d{1,4}\s?[/.\-]\s?\d{1,2}\s?[/.\-]\s?\d{2,4}\b")
_ITEM_HEADER = re.compile(
    r"^(?:qty|quantity|description|item|items|rate|unit\s*price|price|particulars|menge|anzahl|beschreibung|数量|品名|単価)$",
    re.IGNORECASE,
)


def _is_items_header(line: Line) -> bool:
    """A line-item table header ("Description  Qty  Price  Total"): the "Total"
    there heads a column of line amounts, not the invoice total."""
    return any(_ITEM_HEADER.match(c.text.strip(" :")) for c in line.cells)


def _cell_below(lines: list[Line], line_pos: int, cell: Cell) -> tuple[Line, Cell] | None:
    """The cell on the next one or two lines that sits under `cell`."""
    for nxt in lines[line_pos + 1 : line_pos + 3]:
        best, best_overlap = None, 0.0
        for c in nxt.cells:
            overlap = min(c.x1, cell.x1) - max(c.x0, cell.x0)
            if overlap > best_overlap:
                best, best_overlap = c, overlap
        if best is not None:
            return nxt, best
    return None


def collect(doc: Document) -> dict[str, list[Candidate]]:
    cands: dict[str, list[Candidate]] = {f: [] for f in _PARSERS}
    cands["_tax_parts"] = []
    cands["_invalid_dates"] = []
    lines = doc.lines
    label_cache = {(li, ci): find_labels(c.text) for li, ln in enumerate(lines) for ci, c in enumerate(ln.cells)}

    def starts_with_label(li: int, ci: int) -> bool:
        hits = label_cache[(li, ci)]
        return bool(hits) and hits[0].start <= 2

    for li, line in enumerate(lines):
        for ci, cell in enumerate(line.cells):
            hits = label_cache[(li, ci)]
            for hi, hit in enumerate(hits):
                end = hits[hi + 1].start if hi + 1 < len(hits) else len(cell.text)
                region = cell.text[hit.end : end].strip(" :#.-\t")
                parse = _PARSERS[hit.field]
                value, where, raw = parse(region) if region else None, SAME_CELL, region
                pos = (li, cell.x0)

                last_in_cell = hi == len(hits) - 1
                if value is None and last_in_cell:
                    # Look right, skipping nothing but stopping at the next label.
                    for cj in range(ci + 1, min(ci + 4, len(line.cells))):
                        if starts_with_label(li, cj):
                            break
                        text = line.cells[cj].text
                        value = parse(text)
                        if value is not None:
                            where, raw, pos = RIGHT, text, (li, line.cells[cj].x0)
                            break
                title_only = hit.field == "invoice_number" and hit.weight == 0.6
                if (
                    value is None and last_in_cell and not title_only
                    and not (hit.field in MONEY and _is_items_header(line))
                ):
                    below = _cell_below(lines, li, cell)
                    if below and not starts_with_label(below[0].index, below[0].cells.index(below[1])):
                        value = parse(below[1].text)
                        where, raw, pos = BELOW, below[1].text, (below[0].index, below[1].x0)
                if value is None:
                    # "Invoice Date: 31/02/2026": a date was printed but cannot exist.
                    # Report it rather than silently picking some other date.
                    printed = region or (line.cells[ci + 1].text if ci + 1 < len(line.cells) else "")
                    if hit.field in ("invoice_date", "due_date") and (shape := _DATE_SHAPE.search(printed)):
                        cands["_invalid_dates"].append((hit.field, shape.group()))
                    continue
                c = Candidate(value, hit.weight * where, li, hit.text, raw, pos)
                cands[hit.field].append(c)
                if hit.field == "tax":
                    cands["_tax_parts"].append(Candidate(value, c.score, li, cell.text[: hit.end], raw, pos))

    add_unlabelled_amounts(lines, cands, label_cache)
    return cands


# Footer lines whose numbers are identifiers, not money.
_NOT_AN_AMOUNT_LINE = re.compile(
    r"\b(?:bank|account|a/c|iban|swift|bic|sort\s*code|routing|tel|phone|fax|gstin|vat\s*reg|"
    r"registration|company\s*no|ust-?id|pan)\b",
    re.IGNORECASE,
)


def add_unlabelled_amounts(lines: list[Line], cands: dict, label_cache: dict) -> None:
    """Amounts below the line items whose label we do not know ("Amount owing").

    They become weak candidates for every money field; the joint choice in
    resolve_amounts only picks one if it makes subtotal + tax = total work.
    """
    def is_totals_header(li: int) -> bool:
        """A row of labels such as "Value of goods | VAT | Amount owing": text
        only, at least one money label, and not a line-item table header."""
        cells = lines[li].cells
        return (
            not _is_items_header(lines[li])
            and all(parse_money(c.text) is None for c in cells)
            and any(h.field in MONEY for ci in range(len(cells)) for h in label_cache[(li, ci)])
        )

    # Line-item rows carry several amounts (qty, price, line total). The values
    # row of a totals grid does too, so it is recognised by the header above it.
    item_rows = [
        li for li, ln in enumerate(lines)
        if sum(1 for c in ln.cells if parse_money(c.text) is not None) >= 3
        and not (li > 0 and is_totals_header(li - 1))
    ]
    start = max(item_rows) + 1 if item_rows else 0
    for li in range(start, len(lines)):
        cells = lines[li].cells
        values = [v for c in cells if (v := parse_money(c.text)) is not None]
        has_money_label = any(h.field in MONEY for ci in range(len(cells)) for h in label_cache[(li, ci)])
        # "Amount owing   $3,488.03" (two cells) or "Amount owing: $3,488.03" (one)
        labelled_like = len(cells) >= 2 or re.match(r"^[^\d]{3,}:", cells[0].text)
        # Dates, identifiers and other labelled fields hold numbers that are not money.
        has_other_label = any(
            h.field not in MONEY for ci in range(len(cells)) for h in label_cache[(li, ci)]
        )
        if _NOT_AN_AMOUNT_LINE.search(lines[li].text) or has_other_label or find_dates(lines[li].text):
            continue
        if len(values) == 1 and not has_money_label and labelled_like:
            for name in MONEY:
                money_cell = next(c for c in cells if parse_money(c.text) is not None)
                cands[name].append(
                    Candidate(values[0], 0.3, li, "unlabelled", cells[-1].text, (li, money_cell.x0))
                )
        # A row of amounts under a row of headers: "Value of goods | VAT | Amount owing"
        elif len(values) >= 2 and len(values) == len(cells) and li > 0:
            above = lines[li - 1].cells
            if len(above) == len(cells) and all(parse_money(c.text) is None for c in above):
                for ci, c in enumerate(cells):
                    for name in MONEY:
                        cands[name].append(
                            Candidate(parse_money(c.text), 0.3, li, "unlabelled", c.text, (li, c.x0))
                        )


# ---------------------------------------------------------------- vendor & currency


_BUYER_LABEL = re.compile(
    r"bill(?:ed)?\s*to|sold\s*to|ship\s*to|invoice\s*to|deliver\s*to|customer|buyer|client|consignee|recipient",
    re.IGNORECASE,
)


def text_outside_buyer_block(doc: Document) -> list[tuple[int, str]]:
    """Each line's text without the bill-to / ship-to block.

    The block is the cell holding the buyer label, the cells to its right,
    and the cells under it on the next two lines (the buyer's name and
    address). Without this, an unknown supplier billing a known vendor would
    be reported as that vendor.
    """
    hidden: set[tuple[int, int]] = set()
    for li, line in enumerate(doc.lines):
        for ci, cell in enumerate(line.cells):
            if not _BUYER_LABEL.search(cell.text):
                continue
            hidden.update((li, cj) for cj in range(ci, len(line.cells)))
            for lj in range(li + 1, min(li + 3, len(doc.lines))):
                for cj, below in enumerate(doc.lines[lj].cells):
                    if below.x0 >= cell.x0 - 2:
                        hidden.add((lj, cj))
            break
    return [
        (line.index, "  ".join(c.text for ci, c in enumerate(line.cells) if (li, ci) not in hidden))
        for li, line in enumerate(doc.lines)
    ]


def detect_vendor(doc: Document, r: Result) -> Vendor | None:
    match = find_vendor(text_outside_buyer_block(doc))
    if match is None:
        r.values["vendor"] = "unknown"
        r.confidence["vendor"] = 0.2
        r.warnings.append("Vendor name not in the canonical list.")
        return None
    r.values["vendor"] = match.vendor.name
    # 0.82 similarity (the threshold) -> 0.6, exact -> 0.98
    r.confidence["vendor"] = 0.6 + 0.38 * (match.score - 0.82) / 0.18
    if match.score < 0.97:
        r.warnings.append(f"Vendor read as {match.vendor.name} from {match.printed.strip()[:60]!r}.")
    return match.vendor


_COUNTRY_HINTS = [
    ("INR", r"\bindia\b|\bgstin\b|\bcgst\b|\bsgst\b|\bigst\b"),
    ("JPY", r"\bjapan\b|日本|消費税|\btokyo\b|\bosaka\b"),
    ("EUR", r"\bgermany\b|\bdeutschland\b|\bmwst\b|\bust\b|\bgmbh\b"),
    ("GBP", r"\bunited kingdom\b|\bu\.?k\.?\b|\bengland\b|\blondon\b"),
    ("USD", r"\busa\b|\bunited states\b|\bu\.s\.a?\.?\b"),
]


_BUYER_BLOCK = re.compile(
    r"bill(?:ed)?\s*to|sold\s*to|ship\s*to|invoice\s*to|deliver\s*to|customer|buyer|recipient|bruviti",
    re.IGNORECASE,
)


def detect_currency(doc: Document, total_line: int | None, vendor: Vendor | None, r: Result) -> None:
    text = doc.text
    if total_line is not None:
        near = money.count_currencies(doc.lines[total_line].text)
        if near:
            code = max(near, key=near.get)
            r.values["currency"] = code
            r.confidence["currency"] = 0.97 if money.has_code(doc.lines[total_line].text) else 0.93
            return
    counts = money.count_currencies(text)
    if counts:
        code = max(counts, key=counts.get)
        r.values["currency"] = code
        r.confidence["currency"] = 0.9 if len(counts) == 1 else 0.75
        if len(counts) > 1:
            r.warnings.append(f"Several currencies printed ({', '.join(sorted(counts))}); used {code}.")
        return
    if vendor:
        r.values["currency"] = vendor.currency
        r.confidence["currency"] = 0.7
        r.warnings.append(f"No currency printed; used the vendor's currency {vendor.currency}.")
        return
    # Only the sender's block counts: the buyer's address (Pune, India) says
    # nothing about the currency the vendor bills in.
    sender = []
    for line in doc.lines:
        if _BUYER_BLOCK.search(line.text):
            break
        sender.append(line.text)
    sender_text = "\n".join(sender)
    for code, pattern in _COUNTRY_HINTS:
        if re.search(pattern, sender_text, re.IGNORECASE):
            r.values["currency"] = code
            r.confidence["currency"] = 0.4
            r.warnings.append(f"No currency printed; guessed {code} from the address or tax labels.")
            return
    r.warnings.append("No currency found.")


# ---------------------------------------------------------------- dates


_TERMS = [
    re.compile(r"\bnet\s*-?\s*(\d{1,3})\b(?!\s*%)", re.IGNORECASE),
    re.compile(r"\b(\d{1,3})\s*days?\s*net\b", re.IGNORECASE),
    re.compile(r"\b(?:due|payable|pay|payment)\s*(?:with)?in\s*(\d{1,3})\s*days?\b", re.IGNORECASE),
    re.compile(r"\b(?:terms?|payment|zahlungsziel)\b[^0-9\n]{0,25}?(\d{1,3})\s*(?:days?|tage[n]?)\b", re.IGNORECASE),
    re.compile(r"\b(\d{1,3})\s*(?:days?|tage[n]?)\b[^\n]{0,20}\b(?:net|netto|from\s*invoice|after\s*invoice|of\s*invoice)", re.IGNORECASE),
    re.compile(r"\binnerhalb\s*(?:von\s*)?(\d{1,3})\s*tage", re.IGNORECASE),
]
_ON_RECEIPT = re.compile(r"(?:due|payable)\s*(?:up)?on\s*receipt|due\s*immediately|payable\s*immediately|sofort\s*(?:zahlbar|fällig)", re.IGNORECASE)


def _tidy(text: str) -> str:
    """Terms text as quoted in a warning: no dot leaders ("Payment ...... 14 days")."""
    return re.sub(r"\s*[._·]{2,}\s*", " ", text).strip(" :")


def parse_terms(text: str) -> tuple[int, str] | None:
    """The value next to a "Terms" label: "Net 30", "30 days", "Due on receipt".

    Only ever called with the text that belongs to a terms label, which is why
    a bare number ("Payment terms: 30") can be read as days here; the same
    number anywhere else on the page would mean nothing.
    """
    if m := _ON_RECEIPT.search(text):
        return 0, m.group(0).strip()
    m = re.search(r"\bnet\s*-?\s*(\d{1,3})\b|\b(\d{1,3})\s*(?:days?|tage[n]?|日)", text, re.IGNORECASE)
    if m:
        days = int(m.group(1) or m.group(2))
        if 0 < days <= 180:
            return days, _tidy(text)
    if m := re.fullmatch(r"\s*(\d{1,3})\s*\.?\s*", text):
        days = int(m.group(1))
        if 0 < days <= 180:
            return days, f"{days} (no unit printed; read as {days} days)"
    return None


def find_terms(doc: Document, cands: dict) -> tuple[int, str] | None:
    if cands.get("terms"):
        return max(cands["terms"], key=lambda c: (c.score, -c.line)).value
    for line in doc.lines:
        for rx in _TERMS:
            if m := rx.search(line.text):
                days = int(m.group(1))
                if 0 < days <= 180:
                    return days, _tidy(m.group(0))
        if m := _ON_RECEIPT.search(line.text):
            return 0, m.group(0).strip()
    return None


def date_order(doc: Document, vendor: Vendor | None, currency: str | None) -> tuple[bool, str]:
    """Day-first or month-first for ambiguous dates, and why."""
    # A numeric date in this document that can only be read one way settles it.
    for _, _, d in find_dates(doc.text):
        m = re.fullmatch(r"(\d{1,2})\s?([/.\-])\s?(\d{1,2})\s?\2\s?\d{2,4}", d.raw)
        if m and not d.ambiguous:
            a, b = int(m.group(1)), int(m.group(3))
            if a > 12 >= b:
                return True, "other dates on the invoice are day-first"
            if b > 12 >= a:
                return False, "other dates on the invoice are month-first"
    if vendor:
        return vendor.dayfirst, f"{vendor.country} vendor" if vendor.dayfirst else "US vendor"
    if currency == "USD":
        return False, "USD invoice, vendor unknown"
    return True, "vendor unknown"


_NOT_INVOICE_DATE_STRICT = re.compile(
    r"order|deliver|ship|dispatch|despatch|valid|period|expir|\bpo\b|service|supply|print", re.IGNORECASE
)
_NOT_INVOICE_DATE = re.compile(
    _NOT_INVOICE_DATE_STRICT.pattern + r"|due|\bby\b|until|till|before|deadline|pay|settle|bis\b", re.IGNORECASE
)
_DEADLINE = re.compile(r"due|\bby\b|until|till|before|deadline|pay|settle|\bbis\b|期限", re.IGNORECASE)


def unlabelled_dates(doc: Document) -> list[tuple[int, str, ParsedDate]]:
    """Every date with the text that labels it (text before it in the cell,
    or else the cell to its left)."""
    out = []
    for li, line in enumerate(doc.lines):
        for ci, cell in enumerate(line.cells):
            for start, _, pd in find_dates(cell.text):
                label = cell.text[:start].strip()
                left = line.cells[ci - 1].text if ci > 0 else ""
                if not label and (not left or re.search(r"\d", left)) and li > 0:
                    # Header grid: the label is in the row above.
                    for c in doc.lines[li - 1].cells:
                        if min(c.x1, cell.x1) - max(c.x0, cell.x0) > 0 and not re.search(r"\d", c.text):
                            label = c.text
                            break
                if not label:
                    label = left
                out.append((line.index, label, pd))
    return out


def resolve_dates(doc: Document, cands: dict, vendor: Vendor | None, r: Result) -> None:
    inv = max(cands["invoice_date"], key=lambda c: (c.score, -c.line), default=None)
    due_c = [c for c in cands["due_date"] if inv is None or c.line != inv.line or c.raw != inv.raw]
    due = max(due_c, key=lambda c: (c.score, -c.line), default=None)

    inv_conf = inv.score * 0.95 if inv else 0.0
    claimed = {c.value.raw for c in due_c} | ({inv.value.raw} if inv else set())
    loose = [d for d in unlabelled_dates(doc) if d[2].raw not in claimed]
    invalid_invoice_date = any(name == "invoice_date" for name, _ in cands["_invalid_dates"])
    if inv is None and not invalid_invoice_date:
        # No known label: the first date whose label is not about something else.
        for li, label, pd in loose:
            if not _NOT_INVOICE_DATE.search(label):
                inv = Candidate(pd, 0.5, li, label, pd.raw)
                inv_conf = 0.45
                claimed.add(pd.raw)
                break
    if due is None:
        # "Settle by 03/10/2026": an unknown label that reads like a deadline.
        for li, label, pd in loose:
            if pd.raw not in claimed and _DEADLINE.search(label) and not _NOT_INVOICE_DATE_STRICT.search(label):
                due = Candidate(pd, 0.55, li, label, pd.raw)
                break

    dayfirst, why = date_order(doc, vendor, r.values["currency"])
    terms = find_terms(doc, cands)

    ambiguous: list[str] = []
    inv_pd: ParsedDate | None = inv.value if inv else None
    due_pd: ParsedDate | None = due.value if due else None

    # Unknown vendor, both dates ambiguous, terms printed: the reading that
    # makes the terms come out right is the one the vendor meant.
    if vendor is None and terms and inv_pd and due_pd and inv_pd.ambiguous and due_pd.ambiguous:
        for df in (True, False):
            if (due_pd.pick(df) - inv_pd.pick(df)).days == terms[0]:
                dayfirst, why = df, f"matches terms {terms[1]}"
                break

    inv_date = inv_pd.pick(dayfirst) if inv_pd else None
    for pd in (inv_pd, due_pd):
        if pd and pd.ambiguous:
            ambiguous.append(pd.raw)
    if inv_date:
        r.values["invoice_date"] = inv_date
        r.confidence["invoice_date"] = inv_conf - (0.12 if inv_pd.ambiguous else 0)

    due_date = due_pd.pick(dayfirst) if due_pd else None
    if due_date:
        r.values["due_date"] = due_date
        r.confidence["due_date"] = due.score * 0.95 - (0.12 if due_pd.ambiguous else 0)
        if terms and inv_date:
            expected = inv_date + timedelta(days=terms[0])
            if expected != due_date:
                r.warnings.append(
                    f"Printed due date {due_date.isoformat()} differs from terms {terms[1]} "
                    f"({expected.isoformat()}); used the printed date."
                )
                r.confidence["due_date"] -= 0.15
        if inv_date and due_date < inv_date:
            r.warnings.append("Due date is before the invoice date.")
            r.confidence["due_date"] -= 0.2
    elif terms and inv_date:
        r.values["due_date"] = inv_date + timedelta(days=terms[0])
        r.confidence["due_date"] = r.confidence["invoice_date"] * 0.95
        r.warnings.append(f"Due date derived from terms {terms[1]}.")
    elif terms:
        r.warnings.append(f"Payment terms {terms[1]} found, but without an invoice date no due date was calculated.")
    else:
        r.warnings.append("No due date or payment terms found.")

    if ambiguous:
        order = "day-first" if dayfirst else "month-first"
        dates = ", ".join(dict.fromkeys(ambiguous))
        r.warnings.append(f"Date {dates} read as {order} ({why}).")
    for name, raw in cands["_invalid_dates"]:
        if r.values[name] is None:
            r.warnings.append(f"{name.replace('_', ' ').capitalize()} {raw!r} is not a valid calendar date; left empty.")
    if not inv_date and not any(name == "invoice_date" for name, _ in cands["_invalid_dates"]):
        r.warnings.append("No invoice date found.")


# ---------------------------------------------------------------- amounts


def _top(cs: list[Candidate], n: int = 6) -> list[Candidate | None]:
    """Best few distinct printed numbers, plus None ("not printed").

    Distinct by where the number is printed, not by value: on a zero-tax
    invoice the subtotal and the total are the same value on two lines, and
    both must survive.
    """
    seen, out = set(), []
    for c in sorted(cs, key=lambda c: (-c.score, -c.line)):
        if _identity(c) not in seen:
            seen.add(_identity(c))
            out.append(c)
        if len(out) == n:
            break
    return [*out, None]


def tax_candidates(cands: dict) -> list[Candidate]:
    """Tax lines, plus their sum when the tax is split (CGST + SGST, two VAT rates)."""
    out = list(cands["tax"])
    parts: dict[str, Candidate] = {}
    for c in cands["_tax_parts"]:
        key = re.sub(r"\s+", " ", c.label.lower()).strip()
        if not re.search(r"total", key):
            parts.setdefault(key, c)
    if len(parts) >= 2:
        total = sum((c.value for c in parts.values()), Decimal("0"))
        # Separately labelled taxes (CGST + SGST) are parts of one tax.
        score = max(c.score for c in parts.values()) + 0.05
        ordered = sorted(parts.values(), key=lambda c: c.pos or (c.line, 0.0))
        out.append(Candidate(total, score, ordered[-1].line, "sum of tax lines", "",
                             ordered[0].pos, ordered[-1].pos))
    return out


def _identity(c: Candidate) -> tuple:
    return c.pos if c.pos is not None else (c.line, c.raw)


def _follows(first: Candidate, second: Candidate) -> bool:
    """`second` is printed straight after `first`: on the next line, or further
    right on the same line (a row of totals)."""
    if first.pos is None or second.pos is None:
        return False
    (line_a, x_a), (line_b, x_b) = first.end or first.pos, second.pos
    return line_b == line_a + 1 or (line_b == line_a and x_b > x_a)


def _unlabelled_allowed(s: Candidate | None, t: Candidate | None, T: Candidate | None, adds_up: bool) -> bool:
    """When may an amount with no recognised label be used?

    - when subtotal + tax = total, which no stray number does by accident; or
    - when it is the only unlabelled one of the three and sits exactly where
      that field is printed: subtotal, tax, total in that order on adjacent
      lines (or cells of one row). Then it is returned as printed even if
      the totals disagree (rule O2), so a faulty invoice whose total label
      we do not know still reports its printed total, with a warning.
    """
    picked = [c for c in (s, t, T) if c]
    unlabelled = [c for c in picked if c.label == "unlabelled"]
    if not unlabelled or adds_up:
        return True
    return bool(len(unlabelled) == 1 and s and t and T and _follows(s, t) and _follows(t, T))


def resolve_amounts(doc: Document, cands: dict, r: Result) -> int | None:
    subs, taxes, totals = _top(cands["subtotal"]), _top(tax_candidates(cands)), _top(cands["total"])
    best, best_score = (None, None, None), -1.0
    for s, t, T in product(subs, taxes, totals):
        picked = [_identity(c) for c in (s, t, T) if c]
        if len(set(picked)) < len(picked):
            continue  # one printed number cannot be two fields
        adds_up = bool(s and t and T and abs(s.value + t.value - T.value) <= CENT)
        if not _unlabelled_allowed(s, t, T, adds_up):
            continue
        score = sum(c.score for c in (s, t, T) if c)
        if s and t and s.value > t.value:
            score += 0.01  # tax is smaller than the amount it is charged on
        if adds_up:
            score += 1.0
        elif s and T and not t and s.value == T.value:
            score += 0.3
        # A later total is more likely the amount payable than an earlier one.
        if T:
            score += 0.001 * T.line
        if score > best_score:
            best, best_score = (s, t, T), score
    s, t, T = best

    all_amounts = {
        v for ln in doc.lines
        if not find_dates(ln.text) and not _NOT_AN_AMOUNT_LINE.search(ln.text)
        for _, v in money.find_amounts(ln.text)
    }
    consistent = bool(s and t and T and abs(s.value + t.value - T.value) <= CENT)

    # Fill one missing amount from the other two, but only if that exact
    # number is printed somewhere (rule O2: report what is printed).
    derived = None
    if s and t and not T and (s.value + t.value) in all_amounts:
        T, derived = Candidate(s.value + t.value, 0.6, 0), "total"
    elif T and t and not s and (T.value - t.value) in all_amounts:
        s, derived = Candidate(T.value - t.value, 0.6, 0), "subtotal"
    elif s and T and not t and T.value > s.value and (T.value - s.value) in all_amounts:
        t, derived = Candidate(T.value - s.value, 0.6, 0), "tax"
    if derived:
        consistent = True

    for name, c in (("subtotal", s), ("tax", t), ("total", T)):
        if c is None:
            continue
        r.values[name] = c.value
        conf = c.score * 0.9 + (0.08 if consistent else 0)
        r.confidence[name] = conf

    if s and t and T and not consistent:
        r.warnings.append(
            f"Subtotal {s.value} plus tax {t.value} is {s.value + t.value}, "
            f"not the printed total {T.value}."
        )
        for name in ("subtotal", "tax", "total"):
            r.confidence[name] -= 0.25
    if derived:
        r.warnings.append(f"No {derived} label found; took the printed amount that makes the totals add up.")
    for name, c in (("subtotal", s), ("tax", t), ("total", T)):
        if c is not None and c.label == "unlabelled":
            r.warnings.append(f"The {name} label was not recognised; took the amount printed in the {name} position.")
    for name, c in (("subtotal", s), ("tax", t), ("total", T)):
        if c is None:
            r.warnings.append(f"No {name} found.")
    return T.line if T else None


# ---------------------------------------------------------------- main entry


# OCR misreads characters (0/O, 1/l, 5/S) that a text layer never does, so
# every confidence on a page read by OCR is scaled down by this factor.
OCR_CONFIDENCE_FACTOR = 0.8


# When a PDF names several known suppliers, its fields may come from
# different invoices, so every confidence is scaled down by this factor.
SEVERAL_SUPPLIERS_FACTOR = 0.5


def report_several_suppliers(doc: Document, r: Result) -> None:
    """Warn when the document names more than one known supplier.

    The extractor reads one invoice per PDF. Given two (say, a printout with
    a Northwind and a Kestrel invoice), the vendor and invoice number come
    from the first and the totals from the last, so say so instead of
    returning the mix as if it were one invoice.
    """
    names = vendors_named(text_outside_buyer_block(doc))
    if len(names) < 2:
        return
    r.warnings.append(
        f"This PDF names more than one known supplier ({', '.join(names)}). It may contain "
        "several invoices, and the fields may come from different ones; check them, or "
        "upload one invoice per file."
    )
    r.confidence = {name: c * SEVERAL_SUPPLIERS_FACTOR for name, c in r.confidence.items()}


def report_reading(doc: Document, r: Result) -> None:
    """Warnings about how the PDF was read: OCR used, or OCR needed but not possible."""
    if doc.ocr_pages:
        pages = ", ".join(str(p) for p in doc.ocr_pages)
        r.warnings.append(f"Page {pages} had no text layer and was read with OCR; check the values.")
        r.confidence = {name: c * OCR_CONFIDENCE_FACTOR for name, c in r.confidence.items()}
    r.warnings.extend(doc.notes)


def extract(doc: Document) -> dict[str, Any]:
    r = Result()
    if not doc.lines:
        r.values["vendor"] = "unknown"
        r.warnings.append("No text found in the PDF, so no fields could be read.")
        report_reading(doc, r)
        return r.as_json()

    vendor = detect_vendor(doc, r)

    kind = classify(doc)
    if kind != INVOICE and kind != "pro forma invoice":
        # Rule O4: every field null, vendor as found.
        for name in FIELDS[1:]:
            r.values[name] = None
            r.confidence[name] = 0.9
        r.warnings = [w for w in r.warnings if w.startswith("Vendor")]
        r.warnings.append(f"This document is a {kind}, not an invoice; fields left empty.")
        report_several_suppliers(doc, r)
        report_reading(doc, r)
        return r.as_json()
    if kind == "pro forma invoice":
        r.warnings.append("This is a pro forma invoice; check before posting.")

    cands = collect(doc)

    if cands["invoice_number"]:
        best = max(cands["invoice_number"], key=lambda c: (c.score, -c.line))
        r.values["invoice_number"] = best.value
        r.confidence["invoice_number"] = best.score * 0.95
    else:
        r.warnings.append("No invoice number found.")

    total_line = resolve_amounts(doc, cands, r)
    detect_currency(doc, total_line, vendor, r)
    if vendor and r.values["currency"] and r.values["currency"] != vendor.currency:
        r.warnings.append(f"Currency {r.values['currency']} differs from the vendor's usual {vendor.currency}.")
        r.confidence["currency"] -= 0.1
    resolve_dates(doc, cands, vendor, r)
    report_several_suppliers(doc, r)
    report_reading(doc, r)
    return r.as_json()
