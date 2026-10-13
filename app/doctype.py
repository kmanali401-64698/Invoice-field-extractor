"""Is this document an invoice? (Rule O4)

Quotations, delivery notes and statements look like invoices: same vendor,
same items, often the same reference numbers ("Invoice No" on a delivery
note). What tells them apart is the document's own title, so the title is
found first: the largest text, or a cell that is nothing but a document-type
phrase. Body text only decides when there is no title.
"""

import re

from app.layout import Document

INVOICE = "invoice"

_TYPES: list[tuple[str, str]] = [
    ("pro forma invoice", r"pro[\s-]?forma(?:\s*invoice)?"),
    ("credit note", r"credit\s*(?:note|memo)|gutschrift"),
    (INVOICE, r"(?:tax\s*|commercial\s*|sales\s*|vat\s*|gst\s*)?invoice|rechnung|請求書|bill"),
    ("quotation", r"quotation|quote|estimate|angebot|kostenvoranschlag|見積書|御見積書"),
    ("delivery note", r"delivery\s*(?:note|docket|slip|receipt)|packing\s*(?:slip|list|note)|dispatch\s*note|despatch\s*note|goods\s*received\s*note|lieferschein|納品書"),
    ("statement", r"(?:account\s*)?statement(?:\s*of\s*account)?|kontoauszug|請求明細書"),
    ("purchase order", r"purchase\s*order|bestellung|注文書"),
    ("remittance advice", r"remittance\s*advice"),
    ("receipt", r"(?:payment\s*)?receipt|領収書"),
]
_TITLE_RES = [
    (name, re.compile(rf"^\W*(?:{p})\W*(?:(?:no|nr|number|#)\.?\s*[:#]?\s*\S*)?\W*$", re.IGNORECASE))
    for name, p in _TYPES
]
_ANYWHERE = {name: re.compile(rf"(?<![^\W\d_])(?:{p})(?![^\W\d_])", re.IGNORECASE) for name, p in _TYPES}
# Body phrases that only appear on non-invoices, for documents with no title.
_BODY_HINTS = [
    ("quotation", r"quot(?:ation|e)\s*(?:no|number|#)|valid\s*(?:until|till|for)|this\s*quotation|angebotsnummer"),
    ("delivery note", r"delivery\s*note\s*(?:no|number|#)|received\s*in\s*good\s*condition|goods\s*received\s*by"),
    ("statement", r"opening\s*balance|closing\s*balance|statement\s*(?:date|period)|balance\s*brought\s*forward"),
]


def classify(doc: Document) -> str:
    """Return "invoice", or the kind of non-invoice document this is."""
    if not doc.lines:
        return INVOICE
    sizes = sorted(c.size for line in doc.lines for c in line.cells)
    median = sizes[len(sizes) // 2]

    # (font size bucket, has a number after it, line index, type)
    titles: list[tuple[float, bool, int, str]] = []
    for line in doc.lines[:40]:
        for cell in line.cells:
            big = cell.size >= median * 1.3
            for name, rx in _TITLE_RES:
                # A title set in large type can share a cell with the vendor
                # name ("NORTHWIND TRADERS LTD   STATEMENT OF ACCOUNT").
                if rx.match(cell.text) or (big and _ANYWHERE[name].search(cell.text)):
                    has_ref = bool(re.search(r"\d", cell.text))
                    titles.append((round(cell.size / median, 1), has_ref, line.index, name))
                    break
    if titles:
        # Biggest font first. Among equals, a bare title ("DELIVERY NOTE")
        # beats a reference line ("Invoice No: NW-1042"), then the topmost wins.
        titles.sort(key=lambda t: (-t[0], t[1], t[2]))
        return titles[0][3]

    text = doc.text
    if re.search(r"invoice|rechnung|請求書", text, re.IGNORECASE):
        return INVOICE
    for name, pattern in _BODY_HINTS:
        if re.search(pattern, text, re.IGNORECASE):
            return name
    return INVOICE
