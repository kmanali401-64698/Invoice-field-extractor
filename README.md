# Invoice field extraction

A small HTTP service that reads a supplier invoice PDF (with a text layer) and
returns eight header fields in one fixed schema: vendor, invoice number,
invoice date, due date, currency, subtotal, tax and total. Each field comes
with a confidence between 0 and 1, plus warnings for anything a person should
check. It is rule based, needs no network at request time, and answers in
well under a second.

## Install and run (one command)

Requires Python 3.10 or newer. From the repository root:

```bash
./start.sh
```

This creates `.venv` (or reuses a working one), installs `requirements.txt`
into it and starts the service on **port 8000**. On a clean copy the first run
took about 25 seconds here (package install); later runs start in a few seconds.

- If `start.sh` is not executable after cloning: `bash start.sh`
- To use a specific interpreter: `PYTHON=python3.12 ./start.sh`
- Windows (PowerShell): `powershell -ExecutionPolicy Bypass -File start.ps1`.
  Git Bash on Windows can also run `bash start.sh`.

Open http://localhost:8000 for the upload page: choose a PDF, press
**Extract**, and the fields, confidences, warnings and raw JSON appear below.
Errors (for example a non-PDF file) are shown in the status line.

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
parsed, or has no text layer, returns 200 with every field null and a warning,
so one bad file never takes the service down.

Measured latency on this laptop (Windows 11, Python 3.12, 16 local PDFs):
PDF text extraction median 45 ms (slowest 124 ms), field extraction median
15 ms (slowest 34 ms), whole endpoint in-process median 67 ms (slowest 241 ms).
Over HTTP to `127.0.0.1` a request took about 0.09 s. With `localhost`, Windows
added about 0.2 s of IPv6 connect time, giving about 0.3 s in total. Starting
the process (imports) took about 5 s before `/health` answered.

## Tests

After `./start.sh` has created `.venv` (or after `pip install -r requirements.txt`):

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
| `tests/test_api.py` | the HTTP contract (`/`, `/health`, `/extract`), missing or wrong upload field, bad files, no-text PDFs, response schema, the brief's examples, the hand-written invoices, the 1 s budget; and your own samples if `data/samples/ground_truth.json` exists |
| `tests/test_generated.py` | accuracy floor on freshly generated invoices; non-invoices return nulls |

## Measuring accuracy

```bash
python -m scripts.evaluate --count 300 --seed 303      # generate and score 300 invoices
python -m scripts.evaluate --dir data/handwritten       # score the hand-written set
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

- Only PDFs with a text layer. Scanned or image-only PDFs return nulls with a
  warning; there is no OCR.
- Labels are matched from a fixed vocabulary (English, German, Japanese) plus
  fallbacks. An unusual wording for the invoice number or dates can be missed.
  Amounts are more robust because the totals have to add up.
- Confidence scores are heuristic (label strength, position, cross-checks);
  they are not calibrated probabilities.
- Accuracy was measured on synthetic and hand-written invoices only, so real
  invoices will score lower (see DATA.md).
- Long PDFs are read as their first 4 and last 4 pages, to stay within the
  time budget.

## How it works

```
PDF ─▶ layout.py ─▶ doctype.py ─▶ vendors.py ─▶ extract.py ─▶ JSON
       lines of     invoice or    fuzzy match     labels → candidates,
       cells with   quotation /   to Appendix M   joint choice of amounts,
       x positions  delivery note                 dates, terms, currency
```

| Path | Purpose |
|---|---|
| `app/main.py` | HTTP layer: upload checks, error handling, the page at `/` |
| `app/layout.py` | PDF text → lines → cells (split where the gap is wider than a space) |
| `app/labels.py` | label vocabulary (English, German, Japanese) with a weight per label |
| `app/extract.py` | finds values next to / under labels, chooses between candidates, applies the rules |
| `app/dates.py` | date parsing that keeps both readings of an ambiguous date |
| `app/amounts.py` | number formats and currency markers |
| `app/vendors.py` | the Appendix M table and fuzzy name matching |
| `app/doctype.py` | invoice versus quotation / delivery note / statement (rule O4) |
| `app/static/index.html` | the upload page |
| `scripts/generate.py` | synthetic invoice generator (the test data) |
| `scripts/render_text.py` | renders the hand-written `.txt` invoices to PDF |
| `scripts/evaluate.py` | scores the extractor with the brief's metric |
| `data/handwritten/` | 15 hand-written invoices, their PDFs and `expected.json` |

Design decisions and trade-offs are in [NOTES.md](NOTES.md); AI tool use is in [AI.md](AI.md).
