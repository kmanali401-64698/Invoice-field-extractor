import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.extract import FIELDS
from app.main import app
from scripts.evaluate import load_answers

client = TestClient(app)
HANDWRITTEN = Path(__file__).parent.parent / "data" / "handwritten"
EXPECTED = json.loads((HANDWRITTEN / "expected.json").read_text("utf-8"))


def post(pdf: bytes, name: str = "invoice.pdf"):
    return client.post("/extract", files={"file": (name, pdf, "application/pdf")})


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_page_is_served_at_root():
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "/extract" in r.text


def test_brief_example_1_northwind():
    r = post((HANDWRITTEN / "northwind_1042.pdf").read_bytes())
    assert r.status_code == 200
    body = r.json()
    for field, value in EXPECTED["northwind_1042"].items():
        assert body[field] == value, field


def test_brief_example_2_kestrel():
    body = post((HANDWRITTEN / "kestrel_0311.pdf").read_bytes()).json()
    for field, value in EXPECTED["kestrel_0311"].items():
        assert body[field] == value, field
    assert any("month-first" in w for w in body["warnings"])
    assert any("Net 30" in w for w in body["warnings"])


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_handwritten_invoices(name):
    """Invoices written by hand in layouts the generator does not produce."""
    body = post((HANDWRITTEN / f"{name}.pdf").read_bytes()).json()
    wrong = {f: (body[f], v) for f, v in EXPECTED[name].items() if body[f] != v}
    assert not wrong


def test_each_request_is_under_one_second():
    pdf = (HANDWRITTEN / "pinecrest_gst.pdf").read_bytes()
    started = time.perf_counter()
    assert post(pdf).status_code == 200
    assert time.perf_counter() - started < 1.0


@pytest.mark.parametrize(
    ("payload", "status"),
    [(b"", 400), (b"hello, not a pdf", 415), (b"\x89PNG\r\n\x1a\n" + b"\0" * 16, 415)],
)
def test_bad_uploads_are_rejected(payload, status):
    assert post(payload, "x.bin").status_code == status


def test_damaged_pdf_returns_json_not_500():
    r = post(b"%PDF-1.7\n this is not really a pdf")
    assert r.status_code == 200
    body = r.json()
    assert body["vendor"] == "unknown"
    assert body["warnings"]


# --- added during the audit -------------------------------------------------


def test_missing_upload_field_is_rejected():
    assert client.post("/extract").status_code == 422


def test_wrongly_named_upload_field_is_rejected():
    pdf = (HANDWRITTEN / "northwind_1042.pdf").read_bytes()
    r = client.post("/extract", files={"document": ("invoice.pdf", pdf, "application/pdf")})
    assert r.status_code == 422


def test_pdf_with_no_text_layer():
    from fpdf import FPDF

    blank = FPDF()
    blank.add_page()  # a page with nothing on it, like a scan without OCR
    r = post(bytes(blank.output()))
    assert r.status_code == 200
    body = r.json()
    assert body["vendor"] == "unknown"
    assert all(body[f] is None for f in FIELDS[1:])
    assert any("No text" in w for w in body["warnings"])


def test_response_schema_and_confidence_bounds():
    body = post((HANDWRITTEN / "sakura_yen.pdf").read_bytes()).json()
    assert list(body) == [*FIELDS, "confidence", "warnings"]
    assert list(body["confidence"]) == FIELDS
    assert all(isinstance(v, float) and 0 <= v <= 1 for v in body["confidence"].values())
    assert all(isinstance(w, str) for w in body["warnings"])
    assert body["total"] == 216700.0  # JPY printed without decimals, returned as a number


SAMPLES = Path(__file__).parent.parent / "data" / "samples"
SAMPLE_ANSWERS = load_answers(SAMPLES) if SAMPLES.exists() else {}


@pytest.mark.skipif(not SAMPLE_ANSWERS, reason="put sample PDFs and ground_truth.json in data/samples/")
@pytest.mark.parametrize("name", sorted(SAMPLE_ANSWERS))
def test_supplied_samples_match_ground_truth(name):
    body = post((SAMPLES / f"{name}.pdf").read_bytes()).json()
    wrong = {f: (body[f], v) for f, v in SAMPLE_ANSWERS[name].items() if f in FIELDS and body[f] != v}
    assert not wrong


# --- P19 / P20 through the real endpoint, on rendered PDFs ---------------------


def _pdf(lines: list[str]) -> bytes:
    from fpdf import FPDF

    doc = FPDF()
    doc.add_page()
    doc.set_font("Courier", size=10)  # monospaced: two or more spaces separate cells
    for line in lines:
        doc.cell(0, 6, line, new_x="LMARGIN", new_y="NEXT")
    return bytes(doc.output())


def test_p19_through_the_api():
    body = post(_pdf([
        "Northwind Traders",
        "Invoice No:   NW-1",
        "Invoice Date: 14/10/2026",
        "Please pay within 30 days of the invoice date.",
        "Total         GBP 1.00",
    ])).json()
    assert body["total"] == 1.0
    assert body["due_date"] == "2026-11-13"


def test_p20_through_the_api():
    body = post(_pdf([
        "Meridian Industrial GmbH",
        "Rechnungsnummer   RE-7",
        "Datum             14.10.2026",
        "Gesamtbetrag      EUR 1 234,56",
    ])).json()
    assert body["total"] == 1234.56
    assert body["currency"] == "EUR"


def test_two_invoices_in_one_pdf_through_the_api():
    from scripts.render_text import render

    both = (HANDWRITTEN / "northwind_1042.txt").read_text("utf-8") + "\n\n" + \
        (HANDWRITTEN / "kestrel_0311.txt").read_text("utf-8")
    body = post(render(both)).json()
    assert any("more than one known supplier" in w for w in body["warnings"])
    assert all(c <= 0.5 for c in body["confidence"].values())
    # The single-invoice PDFs are unaffected.
    for name in ("kestrel_0311", "northwind_1042"):
        single = post((HANDWRITTEN / f"{name}.pdf").read_bytes()).json()
        assert all(single[f] == v for f, v in EXPECTED[name].items())
        assert not any("more than one known supplier" in w for w in single["warnings"])


# --- request isolation and error hygiene -----------------------------------------


def test_requests_do_not_leak_into_each_other():
    """Alternate between invoices: each answer must depend only on its own file."""
    order = ["kestrel_0311", "northwind_1042", "sakura_yen", "kestrel_0311", "meridian_quotation",
             "northwind_1042", "unknown_vendor", "kestrel_0311"]
    for name in order:
        body = post((HANDWRITTEN / f"{name}.pdf").read_bytes()).json()
        wrong = {f: (body[f], v) for f, v in EXPECTED[name].items() if body[f] != v}
        assert not wrong, name


@pytest.mark.parametrize(
    "payload",
    [b"", b"not a pdf", b"%PDF-1.7\n garbage", b"%PDF-1.4\n%%EOF"],
)
def test_error_responses_hide_internals(payload):
    r = post(payload, "x.pdf")
    text = r.text
    assert "Traceback" not in text and 'File "' not in text
    assert "site-packages" not in text and r"\Users" not in text and "/app/" not in text
