"""OCR for scanned pages (app/layout.py).

Most tests replace Tesseract with a stand-in that returns known words, so
they run anywhere and check everything around OCR: when it is triggered,
how its words are positioned, the warnings, the confidence, and that the
extraction rules work on OCR output. They do NOT measure OCR accuracy.

`test_real_tesseract_reads_a_rendered_invoice` uses the real Tesseract and
is skipped when it is not installed.
"""

import json
import re
from pathlib import Path

import pdfplumber
import pytest
from fastapi.testclient import TestClient
from fpdf import FPDF
from PIL import Image, ImageDraw, ImageFont

from app import layout
from app.extract import FIELDS, extract
from app.main import app

client = TestClient(app)
HANDWRITTEN = Path(__file__).parent.parent / "data" / "handwritten"
EXPECTED = json.loads((HANDWRITTEN / "expected.json").read_text("utf-8"))


# ---------------------------------------------------------------- helpers


def text_page_pdf(lines: list[str], pdf: FPDF | None = None) -> FPDF:
    pdf = pdf or FPDF()
    pdf.add_page()
    pdf.set_font("Courier", size=10)
    for line in lines:
        pdf.cell(0, 6, line, new_x="LMARGIN", new_y="NEXT")
    return pdf


def scanned_page_pdf(lines: list[str], pdf: FPDF | None = None) -> FPDF:
    """A page that is only a picture of text, like a scan: no text layer."""
    image = Image.new("RGB", (1240, 1754), "white")  # A4 at 150 dpi
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=22)
    for i, line in enumerate(lines):
        draw.text((80, 80 + i * 34), line, fill="black", font=font)
    pdf = pdf or FPDF()
    pdf.add_page()
    pdf.image(image, x=0, y=0, w=210)
    return pdf


def words_from_text(text: str) -> list[dict]:
    """What a perfect OCR would return for monospaced text: one dict per word,
    6 pt per character, 12 pt per line, 10 pt type ("#! " marks a larger title)."""
    words = []
    for row, line in enumerate(text.splitlines()):
        size = 10.0
        if line.startswith("#! "):
            line, size = line[3:], 16.0
        for m in re.finditer(r"\S+", line):
            words.append({
                "text": m.group(), "x0": m.start() * 6.0, "x1": m.end() * 6.0,
                "top": row * 12.0, "bottom": row * 12.0 + size * 0.75, "size": size,
            })
    return words


def fake_ocr(text: str):
    calls = []

    def ocr(page):
        calls.append(page.page_number)
        return words_from_text(text)

    ocr.calls = calls
    return ocr


def post(pdf_bytes: bytes) -> dict:
    r = client.post("/extract", files={"file": ("scan.pdf", pdf_bytes, "application/pdf")})
    assert r.status_code == 200
    return r.json()


NORTHWIND = (HANDWRITTEN / "northwind_1042.txt").read_text("utf-8")


# ---------------------------------------------------------------- when OCR runs


def test_text_pdf_never_uses_ocr(monkeypatch):
    def must_not_run(page):
        raise AssertionError("OCR must not run on a page with a text layer")

    monkeypatch.setattr(layout, "ocr_words", must_not_run)
    body = post((HANDWRITTEN / "northwind_1042.pdf").read_bytes())
    assert all(body[f] == v for f, v in EXPECTED["northwind_1042"].items())
    assert not any("OCR" in w for w in body["warnings"])


def test_scanned_pdf_is_read_with_ocr(monkeypatch):
    ocr = fake_ocr(NORTHWIND)
    monkeypatch.setattr(layout, "ocr_words", ocr)
    body = post(bytes(scanned_page_pdf(["(image only)"]).output()))
    assert ocr.calls == [1]
    for field, value in EXPECTED["northwind_1042"].items():
        assert body[field] == value, field
    assert any("read with OCR" in w for w in body["warnings"])


def test_ocr_lowers_confidence(monkeypatch):
    text_body = post((HANDWRITTEN / "northwind_1042.pdf").read_bytes())
    monkeypatch.setattr(layout, "ocr_words", fake_ocr(NORTHWIND))
    ocr_body = post(bytes(scanned_page_pdf(["(image only)"]).output()))
    for field in FIELDS:
        assert ocr_body["confidence"][field] < text_body["confidence"][field] or text_body["confidence"][field] == 0
        assert 0 <= ocr_body["confidence"][field] <= 1


def test_mixed_pdf_only_ocrs_the_scanned_page(monkeypatch):
    # Page 1 has a real text layer (header); page 2 is a scan (totals).
    ocr = fake_ocr("Subtotal        361.60\nVAT 20%          72.32\nAmount Due  GBP 433.92")
    monkeypatch.setattr(layout, "ocr_words", ocr)
    pdf = text_page_pdf(["NORTHWIND TRADERS LTD", "INVOICE", "Invoice No:   NW-1042",
                         "Invoice Date: 03/09/2026", "Due Date:     03/10/2026"])
    scanned_page_pdf(["(image only)"], pdf)
    doc = layout.read_pdf(bytes(pdf.output()))
    assert ocr.calls == [2]
    assert doc.ocr_pages == [2]
    body = extract(doc)
    assert (body["invoice_number"], body["subtotal"], body["tax"], body["total"]) == ("NW-1042", 361.6, 72.32, 433.92)
    assert any("Page 2" in w and "OCR" in w for w in body["warnings"])


# ---------------------------------------------------------------- when OCR cannot help


def test_ocr_unavailable_gives_empty_fields_and_says_why(monkeypatch):
    def unavailable(page):
        raise layout.OcrUnavailable("the Tesseract program is not installed or not on PATH")

    monkeypatch.setattr(layout, "ocr_words", unavailable)
    body = post(bytes(scanned_page_pdf(["Invoice No: 1"]).output()))
    assert body["vendor"] == "unknown"
    assert all(body[f] is None for f in FIELDS[1:])
    assert any("OCR is not available" in w and "Tesseract" in w for w in body["warnings"])


def test_unreadable_scan_gives_empty_fields(monkeypatch):
    monkeypatch.setattr(layout, "ocr_words", lambda page: [])  # e.g. a blank or very blurred scan
    body = post(bytes(scanned_page_pdf([]).output()))
    assert all(body[f] is None for f in FIELDS[1:])
    assert any("OCR found no readable text" in w for w in body["warnings"])
    assert any(w.startswith("No text found") for w in body["warnings"])


def test_tesseract_crash_is_reported_not_raised(monkeypatch):
    class Broken:
        class Output:
            DICT = "dict"

        class TesseractError(Exception):
            pass

        @staticmethod
        def image_to_data(*args, **kwargs):
            raise RuntimeError("tesseract exited with code 1")

    monkeypatch.setattr(layout, "_load_tesseract", lambda: Broken)
    body = post(bytes(scanned_page_pdf(["x"]).output()))
    assert any("Tesseract failed" in w for w in body["warnings"])


# ---------------------------------------------------------------- converting OCR output


def test_ocr_words_are_converted_to_pdf_points_and_noise_is_dropped(monkeypatch):
    dpi = layout.OCR_DPI

    class FakeTesseract:
        class Output:
            DICT = "dict"

        class TesseractError(Exception):
            pass

        @staticmethod
        def image_to_data(image, config, output_type):
            return {
                "text": ["Invoice", "", "NW-1042", "~"],
                "conf": [96, -1, 91, 12],  # "" is a layout box, "~" is a smudge
                "left": [dpi, 0, 2 * dpi, 0],  # 1 inch and 2 inches from the left
                "top": [dpi, 0, dpi, 0],
                "width": [dpi // 2, 0, dpi // 2, 5],
                "height": [dpi // 6, 0, dpi // 6, 5],  # 1/6 inch = 12 pt tall
            }

    monkeypatch.setattr(layout, "_load_tesseract", lambda: FakeTesseract)
    page = pdfplumber.open(__import__("io").BytesIO(bytes(scanned_page_pdf([]).output()))).pages[0]
    words = layout.ocr_words(page)
    assert [w["text"] for w in words] == ["Invoice", "NW-1042"]
    first = words[0]
    assert first["x0"] == pytest.approx(72) and first["x1"] == pytest.approx(108)  # 1 in = 72 pt
    assert first["top"] == pytest.approx(72) and first["bottom"] == pytest.approx(84)
    assert first["size"] == pytest.approx(16)  # 12 pt box / 0.75


def test_a_few_stray_words_still_count_as_a_scan(monkeypatch):
    # Scanners often add a printed footer to an image page: that is not a usable text layer.
    ocr = fake_ocr(NORTHWIND)
    monkeypatch.setattr(layout, "ocr_words", ocr)
    pdf = scanned_page_pdf(["(image)"])
    pdf.set_font("Helvetica", size=8)
    pdf.text(10, 290, "Scanned 1/1")
    doc = layout.read_pdf(bytes(pdf.output()))
    assert ocr.calls == [1] and doc.ocr_pages == [1]


# ---------------------------------------------------------------- existing rules on OCR output


@pytest.mark.parametrize(
    "name",
    [
        "kestrel_0311",  # ambiguous US date 9/3/26, terms Net 30
        "northwind_bad_arithmetic",  # totals that do not add up
        "kestrel_typo_on_receipt",  # zero tax, misspelt vendor, due on receipt
        "meridian_quotation",  # not an invoice
        "meridian_german",  # decimal commas, German labels
    ],
)
def test_existing_rules_hold_on_ocr_output(monkeypatch, name):
    monkeypatch.setattr(layout, "ocr_words", fake_ocr((HANDWRITTEN / f"{name}.txt").read_text("utf-8")))
    body = post(bytes(scanned_page_pdf(["(image only)"]).output()))
    wrong = {f: (body[f], v) for f, v in EXPECTED[name].items() if body[f] != v}
    assert not wrong


# ---------------------------------------------------------------- the real Tesseract


def _tesseract_installed() -> bool:
    layout._tesseract_problem.cache_clear()
    return layout._tesseract_problem() is None


TESSERACT_INSTALLED = _tesseract_installed()


@pytest.mark.skipif(TESSERACT_INSTALLED, reason="Tesseract is installed here")
def test_missing_tesseract_is_detected():
    assert "Tesseract" in (layout._tesseract_problem() or "")


@pytest.mark.skipif(not TESSERACT_INSTALLED, reason="Tesseract is not installed")
def test_real_tesseract_reads_a_rendered_invoice():
    pdf = scanned_page_pdf([
        "NORTHWIND TRADERS LTD",
        "INVOICE",
        "Invoice No:    NW-1042",
        "Invoice Date:  03/09/2026",
        "Due Date:      03/10/2026",
        "Subtotal             361.60",
        "VAT 20%               72.32",
        "Amount Due      GBP  433.92",
    ])
    body = extract(layout.read_pdf(bytes(pdf.output())))
    assert body["vendor"] == "Northwind Traders"
    assert body["invoice_number"] == "NW-1042"
    assert body["total"] == 433.92
    assert any("read with OCR" in w for w in body["warnings"])


def test_words_on_one_ocr_line_share_a_font_size(monkeypatch):
    # "Sub" and "total" have shorter boxes than "225.80"; sizing each word by
    # its own box split "Sub total" into two cells and hid the subtotal label.
    class FakeTesseract:
        class Output:
            DICT = "dict"

        class TesseractError(Exception):
            pass

        @staticmethod
        def image_to_data(image, config, output_type):
            px = layout.OCR_DPI / 72  # pixels per point
            return {
                "text": ["Sub", "total", "225.80"],
                "conf": [95, 95, 95],
                "left": [int(100 * px), int(127 * px), int(200 * px)],  # 9 pt gap between Sub and total
                "top": [int(50 * px)] * 3,
                "width": [int(18 * px), int(27 * px), int(36 * px)],
                "height": [int(6.6 * px), int(6.6 * px), int(9 * px)],
                "block_num": [1, 1, 1], "par_num": [1, 1, 1], "line_num": [1, 1, 1],
            }

    monkeypatch.setattr(layout, "_load_tesseract", lambda: FakeTesseract)
    page = pdfplumber.open(__import__("io").BytesIO(bytes(scanned_page_pdf([]).output()))).pages[0]
    words = layout.ocr_words(page)
    assert len({round(w["size"], 3) for w in words}) == 1
    line = layout._group_lines(words, 0)[0]
    assert [c.text for c in line.cells] == ["Sub total", "225.80"]
