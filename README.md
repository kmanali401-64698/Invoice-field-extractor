# Invoice Field Extractor

A small web service that reads a supplier invoice PDF and returns eight fields
as JSON: **vendor, invoice number, invoice date, due date, currency, subtotal,
tax and total**. Each field comes with a confidence score from 0 to 1, plus
warnings for anything a person should check. Extraction is rule-based Python:
no LLM or external API is called, and it works offline once installed. It is
built for digital PDFs that have a text layer.

## Run the Project on Your Computer

You need:
- **Python 3.10 or newer**;
- **internet access for the first run only**, to download the Python packages
  in `requirements.txt`.

The start scripts create a virtual environment (`.venv`), install the packages
into it and start the server on **port 8000**. You don't need to install
anything else by hand.

Get the code in one of two ways:

- **Git:** clone the repository, then open a terminal in its folder:
  ```bash
  git clone https://github.com/kmanali401-64698/Invoice-field-extractor.git
  cd Invoice-field-extractor
  ```
- **ZIP:** on GitHub, use **Code → Download ZIP**, extract it, and open a
  terminal in the extracted folder (usually `Invoice-field-extractor-main`).

The first start takes a minute or two while packages download. Later starts
take a few seconds.

### Windows (PowerShell)

1. Check that Python is installed:
   ```powershell
   py --version
   ```
   If it isn't, install Python 3.10+ from https://www.python.org/downloads/ and
   tick **"Add python.exe to PATH"** in the installer.
2. Go to the project folder. Use your own path. In File Explorer you can also
   type `powershell` in the address bar of the project folder and press Enter.
   ```powershell
   cd "C:\path\to\Invoice-field-extractor"
   ```
3. Start the service:
   ```powershell
   .\start.ps1
   ```
   If PowerShell says running scripts is disabled (common on new machines, and
   for files from a downloaded ZIP), run this instead. It bypasses the policy
   for this one command only and does not change your settings:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\start.ps1
   ```
4. Your browser opens http://localhost:8000 when the service is ready. If it
   doesn't, open that address yourself. To start without opening the browser,
   run `$env:NO_BROWSER = "1"` first (it lasts until you close that PowerShell
   window); in Git Bash, use `NO_BROWSER=1 bash start.sh`.

### Windows (Git Bash)

```bash
cd /c/path/to/Invoice-field-extractor
bash start.sh
```

Then open http://localhost:8000. The browser also opens automatically here.

### macOS

1. Check Python:
   ```bash
   python3 --version
   ```
   If it is missing or older than 3.10, install it from
   https://www.python.org/downloads/ (or `brew install python` if you use
   Homebrew).
2. Go to the project folder and start the service:
   ```bash
   cd ~/path/to/Invoice-field-extractor
   bash start.sh
   ```
   Running it with `bash` means you don't need `chmod +x`.
3. Open http://localhost:8000.

### Linux (Debian / Ubuntu)

1. Check Python, and install the `venv` module if it is missing. Ubuntu 22.04+
   and Debian 12+ include Python 3.10 or newer.
   ```bash
   python3 --version
   sudo apt update
   sudo apt install python3 python3-venv
   ```
   Other distributions use their own package manager, for example
   `sudo dnf install python3` on Fedora.
2. Go to the project folder and start the service:
   ```bash
   cd ~/path/to/Invoice-field-extractor
   bash start.sh
   ```
3. Open http://localhost:8000.

### Choosing the Python for `start.sh`

`start.sh` uses the first Python 3.10+ it finds (`python3`, then `python`, then
`py -3`). To choose one yourself, set `PYTHON`, for example
`PYTHON=python3.12 bash start.sh`. This only matters when `.venv` is created;
a working `.venv` that already exists is reused.

### Stopping the server

Keep the terminal open while you use the app. To stop the server, click the
terminal and press **Ctrl+C**.

### `localhost:8000` vs `0.0.0.0:8000`

The terminal prints `Uvicorn running on http://0.0.0.0:8000`. That is the
address the server listens on: every network interface on your machine. It is
not a page a browser can open, and clicking it gives `ERR_ADDRESS_INVALID`.
Open **http://localhost:8000** (or http://127.0.0.1:8000) instead.

### Manual setup (without the start scripts)

This does the same as the scripts, one step at a time. Run it from the project
folder.

**Windows (PowerShell):** create the environment with `py` if you have the
Python launcher, or with `python` if that is what works on your machine
(whichever answered `--version` in step 1 above). The other two lines are
the same either way.
```powershell
py -m venv .venv          # or: python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

**macOS / Linux:**
```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

These call the virtual environment's Python directly, so there is no need to
activate it. If you prefer activating it:
- PowerShell: `.venv\Scripts\Activate.ps1` (this is also a script, so the
  execution-policy note above applies);
- macOS/Linux: `source .venv/bin/activate`.

After activating, `python -m ...` uses the environment.

### What has been tested

- **Windows:** `.\start.ps1` and `bash start.sh` under Git Bash (Python 3.12),
  and the manual commands in a fresh virtual environment (Python 3.14).
- **Linux:** a copy of the project folder in a `python:3.12-slim` container
  with `bash start.sh`.
- **Not tested:** macOS, and a fresh `git clone` on a clean machine. Those
  instructions follow the same scripts but have not been run.

## Using the Application

1. Open http://localhost:8000.
2. Drop a PDF onto the upload area, or click it to choose a file. Only PDFs are
   accepted, up to 20 MB.
3. Click **Extract Invoice**.
4. Read the eight fields. Each has a confidence percentage (green, amber or
   red), and the total is highlighted.
5. Read any warnings in the amber box, for example a date whose day/month
   order was guessed, or totals that don't add up. They mark values to check
   by hand.
6. Click **Show JSON response** to see the exact API output, or **Copy JSON**
   to copy it.
7. Click **Upload another invoice** to try a different file.

Sample PDFs to try are in `data/handwritten/` (for example `northwind_1042.pdf`
and `kestrel_0311.pdf`). Extraction is not perfect: unfamiliar layouts or
labels can be missed, which is why the confidence scores and warnings are
there.

## Running the Tests

Run these from the project folder after the service has been started once (so
`.venv` exists). Stop the server first, or use a second terminal.

```powershell
.venv\Scripts\python -m pytest          # Windows
```
```bash
.venv/bin/python -m pytest              # macOS / Linux
```

The tests need no network access and take about a minute and a half. A
successful run ends with a summary line listing passed tests, no failures,
and two skipped tests. The skips are expected: one waits for optional sample
ground-truth files, and one depends on whether Tesseract (OCR) is installed.
For a faster run, add `--deselect tests/test_generated.py`.

## Troubleshooting

| Problem | What to do |
|---|---|
| `python`/`py` not found, or version below 3.10 | Install Python 3.10+ from python.org. On Windows, `python` may open the Microsoft Store: use `py` instead, or tick "Add python.exe to PATH" when installing. Check with `py --version` (Windows) or `python3 --version` (macOS/Linux). |
| `No module named venv` / `ensurepip is not available` (Linux) | `sudo apt install python3-venv`, then delete `.venv` (see the last row) and start again. |
| "running scripts is disabled" (PowerShell) | Use `powershell -ExecutionPolicy Bypass -File .\start.ps1`. This applies to that one command only. |
| Package installation fails | Check your internet connection and rerun the start script. It keeps the existing `.venv` and runs `pip install -r requirements.txt` again, which skips packages already installed and downloads only the missing ones. To see the full error, run the install step by hand: `.venv\Scripts\python -m pip install -r requirements.txt` (Windows) or `.venv/bin/python -m pip install -r requirements.txt`. |
| Port 8000 is already in use | Find what is using it: `Get-NetTCPConnection -LocalPort 8000` (PowerShell) or `lsof -i :8000` (macOS/Linux). Stop that program, or the earlier copy of this server (Ctrl+C in its terminal). |
| Browser didn't open | Open http://localhost:8000 yourself. The automatic opening only happens on Windows. |
| Page "can't be reached" at `0.0.0.0:8000` | Use http://localhost:8000. See the section on `localhost` vs `0.0.0.0` above. |
| Upload rejected | Only PDF files up to 20 MB are accepted. A scanned PDF (an image with no text) returns empty fields with a warning unless OCR is set up (see below). |
| Something seems broken after an update | Delete the virtual environment and start again; it is rebuilt automatically. PowerShell: `Remove-Item -Recurse -Force .venv`. macOS/Linux: `rm -rf .venv`. This only deletes `.venv` inside the project folder. |

## Features

- **Vendors:** recognises the six vendors from the assignment (Northwind
  Traders, Blue Harbour Logistics, Kestrel Components, Meridian Industrial,
  Sakura Precision, Pinecrest Packaging). It copes with printed variants such
  as upper case, Ltd/Inc/GmbH/KK, "Harbor"/"Harbour" and small typos. Any
  other supplier is returned as `unknown`.
- **Labels and layouts:** finds values next to or below their labels, in
  English, German and Japanese wording.
- **Ambiguous dates:** dates such as `03/09/2026` are resolved by the vendor's
  country (month-first for the US, day-first otherwise), with a warning.
- **Due dates:** calculated from payment terms (`Net 30`, `30 days`,
  `due in 30 days`). A printed due date wins over terms that disagree, with a
  warning.
- **Currencies:** GBP, USD, EUR, JPY and INR, read from codes or symbols. When
  none is printed, the vendor's currency is used with lower confidence.
- **Amounts:** formats such as `1,234.56`, `1.234,56`, `1,23,456.00` and
  `¥45,000`. Subtotal, tax and total are returned as printed; if they don't add
  up within 0.01, a warning is added and nothing is corrected.
- **Non-invoices:** quotations, delivery notes and statements return all fields
  as `null`, with the vendor and a warning.
- **Interfaces:** a web page at `/` and a JSON API at `/extract`.

## API

| Method | Path | Description |
|---|---|---|
| GET | `/` | The upload page |
| GET | `/health` | Returns HTTP 200 with `{"status": "ok"}` once the service is ready |
| POST | `/extract` | Multipart form upload with one field, `file`, containing the PDF; returns JSON |

Example (from the project folder, with the server running):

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
  "confidence": {
    "vendor": 0.98, "invoice_number": 0.9, "invoice_date": 0.83, "due_date": 0.78,
    "currency": 0.97, "subtotal": 0.93, "tax": 0.85, "total": 0.93
  },
  "warnings": ["Date 03/09/2026, 03/10/2026 read as day-first (United Kingdom vendor)."]
}
```

Response format:
- Dates are `YYYY-MM-DD`.
- Amounts are JSON numbers rounded to two decimals. JPY amounts, which have no
  decimals, come back as whole numbers such as `216700.0`.
- A field that wasn't found is `null`, with confidence `0`.

Errors:
- **422:** no `file` field;
- **400:** empty file;
- **415:** not a PDF;
- **413:** over 20 MB;
- **200, with all fields `null` and a warning:** a damaged or unreadable PDF.

On a Windows laptop, single-invoice PDFs answered in about 60 ms on average
(at most 128 ms over 17 files).

## Accuracy Evaluation

```bash
.venv/bin/python -m scripts.evaluate --dir data/handwritten     # 15 hand-authored invoices
.venv/bin/python -m scripts.evaluate --count 400 --seed 1001    # 400 generated invoices
```

On Windows, use `.venv\Scripts\python` instead. The evaluator scores each
field by exact match and lists every miss. All of this data was made for the
project, so the scores don't measure accuracy on real invoices.
[DATA.md](DATA.md) explains the data, the method and the current results.

## Optional: OCR for Scanned PDFs

Scanned and handwritten invoices are outside the assignment's scope. As an
extra, a page with no text layer is read with Tesseract OCR when it is
installed:
- **Windows:** `winget install UB-Mannheim.TesseractOCR`
- **macOS:** `brew install tesseract`
- **Debian/Ubuntu:** `sudo apt install tesseract-ocr`

Restart the server after installing. On Windows the default folder
`C:\Program Files\Tesseract-OCR` is found automatically. If Tesseract is
installed somewhere else and is not on PATH, set `TESSERACT_CMD` to the full
path of the program before starting, for example in PowerShell:
`$env:TESSERACT_CMD = "D:\Tools\Tesseract-OCR\tesseract.exe"`.

OCR results get lower confidence and a warning. They take about 2 seconds per
page, and have only been tried on clean images, not real scans. Without
Tesseract, digital PDFs work normally.

## Known Limitations

- **Labels and layouts:** unfamiliar labels or layouts can be missed, mostly
  for the invoice number and dates. Amounts are more robust because the totals
  must add up.
- **Confidence:** the scores are heuristic guides, not calibrated
  probabilities.
- **Accuracy:** it was measured on synthetic and hand-authored invoices only.
  Real invoices will score lower.
- **One invoice per PDF:** a file with several invoices is flagged with a
  warning, not split.
- **Long PDFs:** only the first 4 and last 4 pages are read.

## Project Structure

```
app/              the service (main.py = HTTP layer, extract.py = extraction rules,
                  layout.py = PDF reading, static/index.html = web page)
scripts/          generate.py (test invoices), evaluate.py (accuracy), render_text.py
data/handwritten/ 15 sample invoices with their expected results
tests/            automated tests (pytest)
start.ps1         Windows start script
start.sh          macOS / Linux / Git Bash start script
requirements.txt  Python packages
```

## More Documentation

- [DATA.md](DATA.md): where the test data comes from, how it was used,
  results, and what may break on real invoices
- [NOTES.md](NOTES.md): design decisions, what was cut, next steps
- [AI.md](AI.md): AI tools used during development
