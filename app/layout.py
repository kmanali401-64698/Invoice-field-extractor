"""PDF -> lines of cells.

Invoices put labels and values in columns: "Invoice No:   NW-1042" on one line,
or a row of labels with a row of values under it. Plain text extraction loses
that, so each line here keeps its words' x positions and is split into cells
wherever the horizontal gap between two words is wider than a normal space.

Words come from the PDF's text layer (pdfplumber). A page with no usable
text layer, i.e. a scan, is rendered to an image and read with Tesseract
OCR instead. OCR words are converted to the same shape as pdfplumber words
(text, x0, x1, top, bottom, size in PDF points), so everything after this
module works the same for both.
"""

import io
import os
import re
import shutil
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import pdfplumber

# A gap wider than this many times the font size starts a new cell. A normal
# word space is ~0.25-0.3 em; table columns are separated by at least ~1 em.
CELL_GAP_EM = 0.9

# Longer documents are read as their first and last MAX_PAGES / 2 pages.
MAX_PAGES = 8

# A page whose text layer has fewer real words than this is treated as a scan.
MIN_TEXT_WORDS = 5
# Resolution for rendering a page before OCR: 300 dpi is the usual choice for
# printed text; lower is faster but misreads small digits.
OCR_DPI = 300
# Tesseract scores each word 0-100; below this it is usually noise or a smudge.
OCR_MIN_WORD_CONFIDENCE = 40
# Tesseract page segmentation mode. 6 treats the page as one block of text and
# keeps "361.60" whole; 11 ("sparse text") split it into "361" and ".60".
# Lines and columns are rebuilt from word positions by _group_lines anyway.
OCR_CONFIG = "--psm 6"
# Where the Windows installer puts Tesseract, used when it is not on PATH.
WINDOWS_TESSERACT = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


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
    ocr_pages: list[int] = field(default_factory=list)  # 1-based pages read with OCR
    notes: list[str] = field(default_factory=list)  # problems met while reading, for warnings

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
            if _real_word_count(words) < MIN_TEXT_WORDS:
                words = _words_for_scanned_page(page, page_no + 1, words, doc)
            doc.lines.extend(_group_lines(words, page_no))
    for i, line in enumerate(doc.lines):
        line.index = i
    return doc


# ---------------------------------------------------------------- OCR


class OcrUnavailable(Exception):
    """OCR was needed but cannot run here (pytesseract or Tesseract missing)."""


def _real_word_count(words: list[dict]) -> int:
    return sum(1 for w in words if re.search(r"[A-Za-z0-9]", w["text"]))


def _words_for_scanned_page(page, page_number: int, text_words: list[dict], doc: Document) -> list[dict]:
    """OCR a page that has (almost) no text layer, and record what happened.

    Falls back to whatever text layer exists when OCR is unavailable or reads
    less than it, so a missing Tesseract never makes a page worse than before.
    """
    try:
        ocr = ocr_words(page)
    except OcrUnavailable as e:
        doc.notes.append(f"Page {page_number} has no text layer and OCR is not available ({e}).")
        return text_words
    if _real_word_count(ocr) <= _real_word_count(text_words):
        doc.notes.append(f"Page {page_number} has no text layer and OCR found no readable text on it.")
        return text_words
    doc.ocr_pages.append(page_number)
    return ocr


@lru_cache(maxsize=1)
def _tesseract_problem() -> str | None:
    """Why OCR cannot run here, or None if it can. Checked once per process,
    so a server without Tesseract does not render pages it cannot read."""
    try:
        import pytesseract
    except ImportError:
        return "the pytesseract package is not installed"
    # Use TESSERACT_CMD if set; else, if Tesseract is not on PATH, the folder
    # the Windows installer uses by default.
    command = os.environ.get("TESSERACT_CMD")
    if not command and not shutil.which("tesseract") and Path(WINDOWS_TESSERACT).exists():
        command = WINDOWS_TESSERACT
    if command:
        pytesseract.pytesseract.tesseract_cmd = command
    try:
        pytesseract.get_tesseract_version()
    except (pytesseract.TesseractNotFoundError, OSError):
        return "the Tesseract program is not installed or not on PATH"
    return None


def _load_tesseract():
    if problem := _tesseract_problem():
        raise OcrUnavailable(problem)
    import pytesseract

    return pytesseract


def ocr_words(page) -> list[dict]:
    """Render one pdfplumber page and read it with Tesseract.

    Returns words in the same shape as pdfplumber's extract_words(), with
    positions converted from image pixels to PDF points.
    """
    pytesseract = _load_tesseract()

    # pdfplumber renders with pypdfium2, so no separate PDF-to-image tool is needed.
    image = page.to_image(resolution=OCR_DPI).original
    try:
        data = pytesseract.image_to_data(image, config=OCR_CONFIG, output_type=pytesseract.Output.DICT)
    except (pytesseract.TesseractError, RuntimeError, OSError) as e:
        raise OcrUnavailable(f"Tesseract failed: {e}") from e

    points_per_pixel = 72 / OCR_DPI
    words = []
    for i, text in enumerate(data["text"]):
        text = text.strip()
        if not text or float(data["conf"][i]) < OCR_MIN_WORD_CONFIDENCE:
            continue
        left, top = data["left"][i] * points_per_pixel, data["top"][i] * points_per_pixel
        words.append({
            "text": text,
            "x0": left,
            "x1": left + data["width"][i] * points_per_pixel,
            "top": top,
            "bottom": top + data["height"][i] * points_per_pixel,
            # Tesseract's own line number, used for the font size below.
            "line": (data.get("block_num", [0] * len(data["text"]))[i],
                     data.get("par_num", [0] * len(data["text"]))[i],
                     data.get("line_num", [0] * len(data["text"]))[i]),
        })

    # Font size drives cell splitting and title detection downstream. A word's
    # box only covers its own letters ("tax" is shorter than "Total"), so every
    # word on a line gets the size of the line's tallest box; a box with
    # capitals or digits is about 0.75 of the font size.
    tallest: dict[tuple, float] = {}
    for w in words:
        tallest[w["line"]] = max(tallest.get(w["line"], 0.0), w["bottom"] - w["top"])
    for w in words:
        w["size"] = tallest[w.pop("line")] / 0.75
    return words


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
