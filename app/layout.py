"""PDF text layer -> lines of cells.

Invoices put labels and values in columns: "Invoice No:   NW-1042" on one line,
or a row of labels with a row of values under it. Plain text extraction loses
that, so each line here keeps its words' x positions and is split into cells
wherever the horizontal gap between two words is wider than a normal space.
"""

import io
from dataclasses import dataclass, field

import pdfplumber

# A gap wider than this many times the font size starts a new cell. A normal
# word space is ~0.25-0.3 em; table columns are separated by at least ~1 em.
CELL_GAP_EM = 0.9

# Longer documents are read as their first and last MAX_PAGES / 2 pages.
MAX_PAGES = 8


@dataclass
class Cell:
    text: str
    x0: float
    x1: float
    size: float  # font size, used to find the document title


@dataclass
class Line:
    cells: list[Cell]
    top: float
    page: int
    index: int = 0  # position in the document, set by read_pdf

    @property
    def text(self) -> str:
        return "  ".join(c.text for c in self.cells)


@dataclass
class Document:
    lines: list[Line] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


def _group_lines(words: list[dict], page: int) -> list[Line]:
    """Group words whose vertical centres are close into one line."""
    words = sorted(words, key=lambda w: ((w["top"] + w["bottom"]) / 2, w["x0"]))
    rows: list[list[dict]] = []
    for w in words:
        mid = (w["top"] + w["bottom"]) / 2
        if rows:
            last = rows[-1]
            last_mid = sum((x["top"] + x["bottom"]) / 2 for x in last) / len(last)
            if abs(mid - last_mid) <= max(2.0, 0.4 * w["size"]):
                last.append(w)
                continue
        rows.append([w])

    lines = []
    for row in rows:
        row.sort(key=lambda w: w["x0"])
        cells: list[Cell] = []
        for w in row:
            prev = cells[-1] if cells else None
            if prev and w["x0"] - prev.x1 <= CELL_GAP_EM * max(w["size"], prev.size):
                prev.text += " " + w["text"]
                prev.x1 = w["x1"]
                prev.size = max(prev.size, w["size"])
            else:
                cells.append(Cell(w["text"], w["x0"], w["x1"], w["size"]))
        lines.append(Line(cells=cells, top=min(w["top"] for w in row), page=page))
    return lines


def read_pdf(data: bytes) -> Document:
    doc = Document()
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        pages = list(enumerate(pdf.pages))
        if len(pages) > MAX_PAGES:
            # Header fields are at the start and totals at the end; reading
            # every page of a long document would break the 1 s budget.
            half = MAX_PAGES // 2
            pages = pages[:half] + pages[-half:]
        for page_no, page in pages:
            words = page.extract_words(
                x_tolerance=1.5, y_tolerance=2, keep_blank_chars=False, extra_attrs=["size"]
            )
            doc.lines.extend(_group_lines(words, page_no))
    for i, line in enumerate(doc.lines):
        line.index = i
    return doc


def from_text(text: str, size: float = 10.0) -> Document:
    """Build a Document from monospaced plain text (two or more spaces = new cell).

    Used by tests, so the field logic can be exercised without rendering a PDF.
    """
    import re

    doc = Document()
    for i, raw in enumerate(text.splitlines()):
        if not raw.strip():
            continue
        cells = []
        for m in re.finditer(r"\S+(?: \S+)*", raw):
            cells.append(Cell(m.group(), m.start() * 6.0, m.end() * 6.0, size))
        doc.lines.append(Line(cells=cells, top=i * 12.0, page=0, index=len(doc.lines)))
    return doc
