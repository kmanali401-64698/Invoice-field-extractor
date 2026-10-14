# Invoice field extraction

A small HTTP service that reads a supplier invoice PDF and returns eight
header fields in one fixed schema: vendor, invoice number, invoice date, due
date, currency, subtotal, tax and total. Each field comes with a confidence
between 0 and 1, plus warnings for anything a person should check. It is rule
based, needs no network at request time, and answers digital PDFs in well
under a second. Scanned pages are read with OCR when Tesseract is installed
(see [OCR for scanned PDFs](#ocr-for-scanned-pdfs-optional)).

## Install and run (one command)

Requires Python 3.10 or newer with the standard `venv` module (on
Debian/Ubuntu that is the `python3-venv` package), and internet access for
the first install only. The running service itself needs no network. From
the repository root:

```bash
bash start.sh
```

This creates `.venv` (or reuses a working one), installs `requirements.txt`
into it and starts the service on **port 8000**. Running it through `bash`
works whether or not the file is marked executable after cloning. Later runs
start in a few seconds.

What has been tested: a copy of the project folder (no `.venv`, not a git
clone) in a Linux `python:3.12-slim` container, where the script installed
everything and answered `/health` after about 110 s (first install, mostly
downloads), and on Windows with Git Bash and with `start.ps1`. A fresh
`git clone` on a clean machine has not been tested.

- To use a specific interpreter: `PYTHON=python3.12 bash start.sh`
- Windows (PowerShell): `powershell -ExecutionPolicy Bypass -File start.ps1`.
  Git Bash on Windows can also run `bash start.sh`.

Open **http://localhost:8000** for the upload page: choose a PDF, press
**Extract**, and the fields, confidences, warnings and raw JSON appear below.
Errors (for example a non-PDF file) are shown in the status line. On Windows
the start scripts open this page for you as soon as the service is ready (set
`NO_BROWSER=1` to stop that).

The terminal will also show `Uvicorn running on http://0.0.0.0:8000`. That
is the address the server *listens* on (every network interface, so it can
be reached from a container or another machine). It is not a page a browser
can open: clicking it gives `ERR_ADDRESS_INVALID`. Use http://localhost:8000
or http://127.0.0.1:8000.

Once it is up:

| Method | Path | What it does |
|---|---|---|
| GET | `/` | Upload page: choose a PDF and see the extracted fields |
| GET | `/health` | `{"status": "ok"}` once the service can answer |
| POST | `/extract` | Multipart form upload, field `file` = the PDF; returns JSON |

```bash
curl -F "file=@data/handwritten/northwind_1042.pdf" http://localhost:8000/extract
```

```json
{
  "vendor": "Northwind Traders",
  "invoice_number": "NW-1042",
  "invoice_date": "2026-09-03",
  "due_date": "2026-10-03",
  "currency": "GBP",
  "subtotal": 361.6,
  "tax": 72.32,
  "total": 433.92,
  "confidence": {"vendor": 0.98, "invoice_number": 0.9, "invoice_date": 0.83, "...": "..."},
  "warnings": ["Date 03/09/2026, 03/10/2026 read as day-first (United Kingdom vendor)."]
}
```

Errors: a request without a `file` field returns 422, an empty upload 400, a
file that is not a PDF 415, and anything over 20 MB 413. A PDF that cannot be
parsed, or has no readable text even after OCR, returns 200 with every field
null and a warning saying why, so one bad file never takes the service down.

Measured latency through the live API (Windows 11 laptop, Python 3.12, HTTP to
`127.0.0.1`, network blocked to prove nothing is fetched): 17 single-invoice
digital PDFs took **mean 100 ms, slowest 183 ms**, with OCR never triggered. A
7-page document (the assignment brief itself) took 1.15 s, of which about
0.7 s is pdfplumber reading 7 dense pages. With `localhost` instead of
`127.0.0.1`, Windows adds about 0.2 s of IPv6 connect time on the client side.

## OCR for scanned PDFs (optional)

**What it does.** A "digital" PDF (made by accounting software) contains the
text itself, and pdfplumber reads it exactly. A *scanned* PDF is only a
picture of a page, with no text inside. For those pages the service:

1. notices the page has fewer than 5 real words in its text layer,
2. renders that page to a 300 dpi image (pdfplumber does this itself, with
   no extra PDF tool needed),
3. asks Tesseract OCR for every word *and its position* on the image,
4. converts those positions from pixels to PDF points, and gives every word
   on a line the same font size (the tallest box on that line), so the words
   look exactly like pdfplumber's words to the rest of the code.

From there everything is the same: label matching, the totals check, dates,
currency, warnings. Nothing has to be chosen by the user: each page is checked
on its own, so a PDF with a digital first page and a scanned second page works
too.

**How you can tell.** Fields read by OCR get 80% of their usual confidence,
because OCR can misread characters (0/O, 1/l, 5/S). The response also warns:
`"Page 1 had no text layer and was read with OCR; check the values."`

**Without Tesseract** the service still starts and reads every digital PDF
normally. A scanned page then returns empty fields with a warning such as
`"Page 1 has no text layer and OCR is not available (the Tesseract program is
not installed or not on PATH)."`

### Installing Tesseract on Windows

`pip install -r requirements.txt` (done by the start scripts) installs the
Python wrapper `pytesseract`. Tesseract itself is a separate program:

1. Download the Windows installer from the UB Mannheim build page:
   https://github.com/UB-Mannheim/tesseract/wiki (or run
   `winget install UB-Mannheim.TesseractOCR`).
2. Run it and keep the default folder, `C:\Program Files\Tesseract-OCR`.
   English is included.
3. That's enough: the service also looks in `C:\Program Files\Tesseract-OCR`
   when Tesseract is not on PATH. If you installed it somewhere else, set the
   environment variable `TESSERACT_CMD` to the full path of `tesseract.exe`.
   (Optional: add the folder to PATH via Start → "Edit the system environment
   variables" → Environment Variables → **Path** → Edit → New, so that
   `tesseract --version` works in a terminal.)
4. Restart the service. It checks for Tesseract once, at the first scanned page.

macOS: `brew install tesseract`. Debian/Ubuntu: `sudo apt install tesseract-ocr`.
No other system tool is needed: pdfplumber renders the pages itself, so
Poppler and `pdf2image` are not required.

## Tests

After `bash start.sh` has created `.venv` (or after `pip install -r requirements.txt`):

```bash
.venv/bin/python -m pytest
```

On Windows use `.venv\Scripts\python -m pytest`. The tests need no network.
They take about a minute, most of it in `tests/test_generated.py`, which
renders 160 synthetic PDFs. For the fast suite (about 10 seconds), run
`python -m pytest --deselect tests/test_generated.py`.

| File | Covers |
|---|---|
| `tests/test_dates.py` | date formats, day/month ambiguity |
| `tests/test_amounts.py` | number formats (1,234.56 / 1.234,56 / 1,23,456.00 / ¥45,000), currency markers |
| `tests/test_vendors.py` | vendor name variants, typos, look-alike companies that must stay `unknown` |
| `tests/test_rules.py` | business rules O1 to O5, the vendor-country date rule, invalid dates, supplier vs customer, all five currencies, split GST, item-table traps |
| `tests/test_ocr.py` | when OCR runs (text, scanned and mixed PDFs), OCR unavailable or failing, unreadable scans, pixel-to-point conversion, existing rules on OCR output; one real-Tesseract test that is skipped when Tesseract is not installed |
| `tests/test_api.py` | the HTTP contract (`/`, `/health`, `/extract`), missing or wrong upload field, bad files, no-text PDFs, response schema, the brief's examples, the hand-authored invoices, the 1 s budget; and your own samples if `data/samples/ground_truth.json` exists |
| `tests/test_generated.py` | accuracy floor on freshly generated invoices; non-invoices return nulls |
| `tests/test_evaluate.py` | the scorer: a field missing from the ground truth is never counted as correct |
| `tests/test_open_browser.py` | the start scripts listen on 0.0.0.0 but send you to http://localhost:8000 |

## Measuring accuracy

```bash
python -m scripts.evaluate --count 300 --seed 303      # generate and score 300 invoices
python -m scripts.evaluate --dir data/handwritten       # score the hand-authored set
python -m scripts.generate --count 50 --out data/generated   # write PDFs to look at
```

`evaluate` prints exact-match accuracy per field (the brief's metric), a
breakdown by layout, language, date format and so on, and every miss. See
[DATA.md](DATA.md) for where the data comes from and what the numbers mean.

To score your own PDFs, put them in a folder with a `ground_truth.json`
(either `{"file.pdf": {field: value, ...}}` or a list of objects with a
`file` key) and run `python -m scripts.evaluate --dir that/folder`. A folder
at `data/samples/` is also checked by the test suite.

## Known limitations

- One invoice per PDF. A file holding several invoices (for example a
  printout of the brief's Appendix N, which shows a Northwind and a Kestrel
  invoice) is not split. Its fields can mix the invoices, so the response
  warns that more than one known supplier is named and halves every
  confidence.
- OCR (scanned pages) needs Tesseract installed separately, has only been
  tried on clean renders rather than real scans (see DATA.md), and takes about
  2 s per page. Scanned PDFs therefore do not meet the 1 s target. Digital
  PDFs are unaffected, because OCR only runs on pages without a text layer.
- Labels are matched from a fixed vocabulary (English, German, Japanese) plus
  fallbacks. An unusual wording for the invoice number or dates can be missed.
  Amounts are more robust because the totals have to add up.
- Confidence scores are heuristic (label strength, position, cross-checks);
  they are not calibrated probabilities.
- Accuracy was measured on synthetic and hand-authored invoices only, so real
  invoices will score lower (see DATA.md).
- Long PDFs are read as their first 4 and last 4 pages, to stay within the
  time budget. Reading costs about 0.1 s per dense page, so an 8-page digital
  invoice can approach the 1 s target; single-page invoices take about 0.1 s.

## How it works

```
PDF ─▶ layout.py ─▶ extract.py ───────────────────────────────▶ JSON
       lines of     vendor (vendors.py) → document type (doctype.py)
       cells with   → labels → candidates (labels.py) → joint choice of
       x positions  amounts, dates, terms, currency (amounts.py, dates.py)
```

| Path | Purpose |
|---|---|
| `app/main.py` | HTTP layer: upload checks, error handling, the page at `/` |
| `app/layout.py` | PDF text → lines → cells (split where the gap is wider than a space); OCR with Tesseract for pages without a text layer |
| `app/labels.py` | label vocabulary (English, German, Japanese) with a weight per label |
| `app/extract.py` | finds values next to / under labels, chooses between candidates, applies the rules |
| `app/dates.py` | date parsing that keeps both readings of an ambiguous date |
| `app/amounts.py` | number formats and currency markers |
| `app/vendors.py` | the Appendix M table and fuzzy name matching |
| `app/doctype.py` | invoice versus quotation / delivery note / statement (rule O4) |
| `app/static/index.html` | the upload page |
| `scripts/generate.py` | synthetic invoice generator (the test data) |
| `scripts/render_text.py` | renders the hand-authored `.txt` invoices to PDF |
| `scripts/evaluate.py` | scores the extractor with the brief's metric |
| `scripts/open_browser.py` | opens http://localhost:8000 once the service is ready (Windows start scripts) |
| `data/handwritten/` | 15 hand-authored invoices, their PDFs and `expected.json` |

Design decisions and trade-offs are in [NOTES.md](NOTES.md); AI tool use is in [AI.md](AI.md).
