"""The label vocabulary: how vendors name each field.

Each entry is (field, weight, pattern). The weight says how sure we are that a
value next to this label is the field: "Invoice Date" is unambiguous (1.0), a
bare "Date" is not (0.7), because it could be an order or delivery date.

When labels overlap ("Total" inside "Total excl. VAT"), the longest match at a
position wins, so specific labels never lose to generic ones.
"""

import re
from dataclasses import dataclass

# (field, weight, pattern)
_LABELS: list[tuple[str, float, str]] = [
    # --- invoice number
    ("invoice_number", 1.0, r"invoice\s*(?:no|nr|num|number|#|ref(?:erence)?(?:\s*no)?)\.?\s*#?"),
    ("invoice_number", 1.0, r"inv\.?\s*(?:no|nr|#|number|num)\.?"),
    ("invoice_number", 1.0, r"rechnungs?\s*-?\s*(?:nummer|nr\.?)"),
    ("invoice_number", 1.0, r"請求書番号|請求番号|インボイス番号"),
    ("invoice_number", 0.85, r"bill\s*(?:no|number|#)\.?"),
    ("invoice_number", 0.8, r"invoice(?=\s*[:#]?\s*[A-Za-z]{0,6}[-/]?\d)"),
    ("invoice_number", 0.7, r"document\s*(?:no|number|#)\.?|doc\.?\s*(?:no|#)\.?"),
    ("invoice_number", 0.7, r"reference\s*(?:no|number|#)?\.?|ref\.?\s*(?:no|#)?\.?"),
    ("invoice_number", 0.5, r"no\.|nr\.|number|#"),
    # The title alone ("INVOICE    BHL-60017"): the number may sit in the next cell.
    ("invoice_number", 0.6, r"^\s*(?:tax\s*|commercial\s*)?invoice\s*$"),
    # --- invoice date
    ("invoice_date", 1.0, r"invoice\s*date|date\s*of\s*invoice|invoice\s*dt\.?|inv\.?\s*date"),
    ("invoice_date", 1.0, r"rechnungsdatum|ausstellungsdatum"),
    ("invoice_date", 1.0, r"請求日|発行日"),
    ("invoice_date", 0.95, r"(?:issue|billing|document)\s*date|date\s*of\s*issue|date\s*issued|issued\s*(?:on|date)?"),
    ("invoice_date", 0.85, r"dated"),
    ("invoice_date", 0.7, r"date|datum"),
    ("invoice_date", 0.7, r"日付"),
    ("invoice_date", 0.6, r"tax\s*point(?:\s*date)?"),
    # --- due date
    ("due_date", 1.0, r"(?:payment\s*)?due\s*date|date\s*due|due\s*(?:on|by)|payment\s*due(?:\s*(?:on|by))?"),
    ("due_date", 1.0, r"pay(?:able|ment)?\s*by|pay\s*before|f[äa]llig(?:keitsdatum|\s*am)?|faellig\w*|zahlbar\s*bis"),
    ("due_date", 1.0, r"支払期限|お支払期限|支払期日"),
    ("due_date", 0.8, r"due"),
    # --- payment terms (turned into a due date by rule O1)
    ("terms", 1.0, r"(?:payment\s*)?terms|terms\s*of\s*payment|zahlungs(?:bedingungen|ziel)"),
    ("terms", 1.0, r"支払条件"),
    # --- subtotal
    ("subtotal", 1.0, r"sub\s*-?\s*total|zwischensumme"),
    ("subtotal", 1.0, r"小計"),
    ("subtotal", 1.0, r"net\s*(?:amount|total|value)|total\s*net|nettobetrag|netto\s*(?:betrag|summe)|summe\s*netto|gesamt\s*netto"),
    ("subtotal", 1.0, r"(?:total|amount)\s*(?:before|excl(?:\.|uding)?|ex\.?|w/?o|without)\s*(?:tax|vat|gst|mwst)"),
    ("subtotal", 0.95, r"taxable\s*(?:amount|value)|goods\s*(?:total|value)|merchandise\s*total|items?\s*total"),
    ("subtotal", 0.8, r"netto"),
    # --- tax
    ("tax", 1.0, r"total\s*(?:tax|vat|gst|mwst)|(?:tax|vat|gst)\s*(?:total|amount)|total\s*sales\s*tax"),
    ("tax", 0.9, r"(?:sales\s*|consumption\s*|value\s*added\s*)?tax|vat|gst|igst|cgst|sgst|utgst|hst|jct|mwst\.?|ust\.?|umsatzsteuer|mehrwertsteuer"),
    ("tax", 0.9, r"消費税"),
    # --- total
    ("total", 1.0, r"grand\s*total|total\s*(?:amount\s*)?(?:due|payable)|amount\s*(?:due|payable)|balance\s*(?:due|payable)"),
    ("total", 1.0, r"invoice\s*(?:total|amount)|total\s*(?:incl(?:\.|uding)?|inc\.?|with)\s*(?:tax|vat|gst|mwst)|total\s*to\s*pay|pay\s*this\s*amount|please\s*pay|amount\s*to\s*pay"),
    ("total", 1.0, r"rechnungsbetrag|gesamtbetrag|bruttobetrag|endbetrag|zahlbetrag|zu\s*zahlen(?:der\s*betrag)?|gesamtsumme|summe\s*brutto"),
    ("total", 1.0, r"ご請求金額|請求金額|合計金額"),
    ("total", 0.85, r"total\s*amount|amount\s*total"),
    ("total", 0.7, r"total|gesamt|summe|balance"),
    ("total", 0.7, r"合計"),
]

# Words that, right before a generic label, mean it belongs to something else:
# "PO Date", "Order No.", "Customer Ref", "Opening Balance".
_BLOCKED_BEFORE = {
    "invoice_number": r"(?:po|p\.o\.|order|purchase|customer|cust|account|acct|a/c|vat|tax|gst|gstin|phone|tel|fax|reg|registration|company|quote|quotation|delivery|your|client|item|part|sku|serial|contract|project|job|ust-?id|id|shipment|tracking|payment|bank|sort|iban|swift|routing|abn|ein|pan)",
    "invoice_date": r"(?:due|order|delivery|ship|shipping|shipment|dispatch|despatch|po|payment|supply|valid|expiry|expiration|print|printed|service|statement|quote|quotation|contract|start|end|period|value|booking|delivered|pay|reference)",
    "due_date": r"(?:amount|balance|total|sum|now|past|over)",
    "tax": r"(?:incl|including|inc|excl|excluding|before|ex|without|w/o|after|plus|net|pre)\.?",
    "total": r"(?:sub|opening|previous|prior|carried|brought|running|page|line|item|items|qty)",
}
# ... and words right after a generic label that do the same: "VAT No.", "Total Qty".
_BLOCKED_AFTER = {
    "tax": r"(?:-?\s*id\w*|-?\s*nr\b|no\b|number|reg|#|registration|code|invoice|point|rate|exempt|identification|ref|\s*%\s*$)",
    "total": r"(?:qty|quantity|items?|units?|pcs|pieces|weight|hours|hrs|pages|lines|discount|net|excl|before)",
    "invoice_date": r"(?:of\s*(?:order|delivery|supply|shipment))",
    "invoice_number": r"(?:date|dt\b)",
}

_BEFORE_RE = {f: re.compile(rf"(?:^|[\s(]){p}\s*[:.]?\s*$", re.IGNORECASE) for f, p in _BLOCKED_BEFORE.items()}
_AFTER_RE = {f: re.compile(rf"^\s*[:.]?\s*{p}", re.IGNORECASE) for f, p in _BLOCKED_AFTER.items()}


def _compile(pattern: str) -> re.Pattern:
    if re.search("[　-鿿]", pattern):
        # Japanese labels: there are no word boundaries between characters.
        return re.compile(pattern, re.IGNORECASE)
    return re.compile(rf"(?<![^\W\d_])(?:{pattern})(?![^\W\d_])", re.IGNORECASE)


LABELS = [(f, w, _compile(p)) for f, w, p in _LABELS]


@dataclass
class LabelHit:
    field: str
    weight: float
    start: int
    end: int
    text: str


def find_labels(text: str) -> list[LabelHit]:
    """Non-overlapping label matches in one cell, left to right."""
    hits: list[LabelHit] = []
    for field, weight, rx in LABELS:
        for m in rx.finditer(text):
            if m.end() == m.start():
                continue
            before, after = text[: m.start()], text[m.end() :]
            if field in _BEFORE_RE and weight < 1.0 and _BEFORE_RE[field].search(before):
                continue
            if field in _AFTER_RE and _AFTER_RE[field].search(after):
                continue
            hits.append(LabelHit(field, weight, m.start(), m.end(), m.group()))
    # Longest match at each position wins; then drop anything overlapping it.
    hits.sort(key=lambda h: (h.start, -(h.end - h.start), -h.weight))
    chosen: list[LabelHit] = []
    for h in hits:
        if chosen and h.start < chosen[-1].end:
            continue
        chosen.append(h)
    return chosen
