# Data: where it came from, how it was used, what will break

The brief supplies no data beyond Appendix M (six vendors), Appendix N (two
invoices as text) and the rules in Appendix O. Everything else here I made
myself, in three sets that are used differently.

## 1. Synthetic invoices: `scripts/generate.py`

A generator builds a random invoice and then renders it to PDF with `fpdf2`, so the right answer
is known exactly. Each document records every random choice in `meta`, so each miss can be traced back to the
variation that caused it.

What varies, per document:

| Dimension | Values |
|---|---|
| Vendor | the 6 from Appendix M (90%) or one of 7 unknown companies (10%), including look-alikes that must **not** match: Northgate Supplies, Blue Ridge Freight, Sakura Foods, Meridian Consulting, Kessler Werkzeuge |
| Vendor name as printed | upper/title case; with or without Ltd / Limited / plc / Inc / LLC / GmbH / KK / K.K. / Pvt Ltd; "Harbor" for "Harbour"; a random one-letter typo in 15% |
| Document type | invoice (93%), quotation, delivery note (sometimes carrying an "Invoice No" reference), statement |
| Layout | 7: label-value block, boxed header grid (labels row over values row), right-hand details column, two pairs per line (Appendix N Kestrel style), "Label: value" prose, totals as a grid, monospaced |
| Language of labels | English; German for 60% of Meridian invoices; Japanese for 35% of Sakura invoices |
| Label wording | 6 to 12 synonyms per field, e.g. "Invoice No", "Reference #", "Bill No", "Rechnungs-Nr.", "請求番号" |
| Date format | by country: dd/mm/yyyy, m/d/yy, d Month yyyy, Mon d, yyyy, dd.mm.yyyy, yyyy.mm.dd, 2026年9月3日, ISO, German month names. 40% of documents force day ≤ 12, so day and month are genuinely ambiguous |
| Due date | printed date / terms only ("Net 30", "30 days", "Zahlbar innerhalb von 14 Tagen") / both agreeing / both disagreeing (rule O1) / neither |
| Amount format | 1,234.56, 1234.56, 1.234,56 (DE), 1,23,456.00 (IN), ¥45,000 (no decimals, rule O5) |
| Currency marking | ISO code, symbol, or nothing printed (10%, rule O3) |
| Tax | UK VAT 20 or 5%; US sales tax 0 to 8.875%; German MwSt 19%; Japanese consumption tax 10%; Indian CGST + SGST or IGST |
| Distractors | PO numbers, order/delivery/ship dates, VAT and GST registration numbers, phone numbers, bank details, a "Total" column in the item table |
| Faults | total off by a small amount in 5% (rule O2) |

**Held-out wording.** Some labels are deliberately left out of the extractor's vocabulary
(`app/labels.py`), e.g. "Our ref", "Raised on", "Settle by", "Amount owing",
"Value of goods", "Endsumme", "Beleg-Nr.". They stand in for the brief's
"labels you have not seen". They are flagged in `meta.holdout_labels`, so their
effect is reported on its own line.

**How it was used.**

- *Development:* seed 101 (200 invoices). I read every miss and fixed its general
  cause, never the single document.
- *Checking for overfitting:* seeds 202, 303, 404 and 505 were scored in that
  order, each one before looking at its misses. Seed 303 found three real bugs
  (a German VAT ID read as tax, the buyer's address deciding the currency,
  terms in a header grid) and seed 404 found two (a statement title merged
  with the vendor name, a bank account number taken as an amount). Each was
  fixed with a regression test in `tests/test_rules.py`. Seed 505 is the final
  run, made after the last fix.
- *Tests:* `tests/test_generated.py` generates 40 invoices (seed 31337) and fails
  below 95% field accuracy. It also checks every non-invoice in 120 documents
  returns nulls.

## 2. Hand-written invoices: `data/handwritten/`

15 invoices typed by hand as text, in layouts and wordings the generator does
not produce. They are rendered as monospaced PDFs by `scripts/render_text.py`,
the way the brief prints Appendix N, and their answers are in `expected.json`. They include
both Appendix N invoices; the brief's Example 3 (unknown Indian vendor, split
GST); a German invoice with "Rechnung", "Summe netto" and euro amounts with
decimal commas; Japanese yen with an unseen total label ("Amount Billed"); Indian lakh
grouping; a US header row with an unambiguous date; a delivery note, a quotation and a statement;
an O2 arithmetic fault; an O3 no-currency invoice; an O1 terms/due-date conflict;
and a misspelt vendor ("Kestrell Componets") with "Due upon receipt".

They were scored **once, before any change made for them**: 119 of 120 fields
correct. The miss was an invoice number printed next to the title with no label
("INVOICE   BHL-60017"); after the fix all 120 are correct. Caveat: I wrote these
knowing how the extractor works, so they are easier than truly unseen data.
`tests/test_api.py` runs all 15 through the HTTP endpoint.

## 3. Unit-test snippets: `tests/test_*.py`

Short text invoices, built with `layout.from_text`, that each pin one behaviour:
each Appendix O rule, the vendor-country date rule, split GST, the item-table
"Total" trap, VAT and USt-IdNr registration numbers, and the buyer's address not
deciding the currency. The audit added more: a known vendor named in the
bill-to block must not become the supplier, impossible dates such as 31/02/2026
are rejected and reported, terms without an invoice date give no due date,
numbers from dates and IDs are never used as amounts, every currency and
vendor, nine invoice-number labels, and no repeated warnings. Later passes
added tests for payment instructions ("Please pay within 30 days"),
space-separated thousands, durations and malformed numbers, a terms label
followed by a bare number, unknown amount labels on invoices whose totals
disagree, a zero-tax invoice, and both fixes through the API on rendered PDFs.

## 4. OCR tests: `tests/test_ocr.py`

There are **no genuine scanned invoices** in this project. The OCR tests build
image-only PDFs (text drawn onto a picture with Pillow, then embedded with
fpdf2), so they contain no text layer, just like a scan. Tesseract is then
replaced by a stand-in that returns known words with positions, taken from
the hand-written invoices. This checks when OCR runs (digital, scanned and
mixed PDFs), the conversion from pixels to points, the warnings and
confidence, failure handling, and that the extraction rules give the same
answers on OCR words. It says nothing about how well Tesseract reads real
scans. One test runs the real Tesseract on a rendered invoice; it is skipped
when Tesseract is not installed.

**Real-OCR measurement (Tesseract 5.4, this laptop).** Each hand-written
invoice PDF was rendered at 200 dpi and saved as an image-only PDF, then run
through the whole pipeline.

| OCR settings | Fields correct (of 120) | Time per page |
|---|---|---|
| First version: `--psm 11`, font size from each word's box | 93 (77.5%) | about 2.1 s |
| `--psm 6` (whole page as one block keeps "361.60" whole) | 101 (84.2%) | about 2.0 s |
| `--psm 6` + one font size per OCR line (final) | 110 (91.7%) | about 2.0 s |

The second fix was a real bug in my conversion: short words like "tax" got a
smaller font size, which split "Sub total" into two cells. The other modes
tried (`--psm 3`, `--psm 4`) scored 82.5% and 81.7%. These 15 documents were
used both to choose the settings and to measure them, and they are clean
renders, so 91.7% is an optimistic upper bound for real scans.

## Results (exact match per field, the brief's metric)

| Set | Docs | vendor | inv. no | inv. date | due date | currency | subtotal | tax | total | all fields |
|---|---|---|---|---|---|---|---|---|---|---|
| Synthetic seed 404 (before its 2 fixes) | 400 | 100% | 99.8% | 99.8% | 100% | 99.5% | 99.0% | 99.8% | 99.0% | **99.6%** |
| Synthetic seed 505 (first scoring, untouched) | 400 | 100% | 100% | 100% | 100% | 100% | 99.8% | 100% | 99.8% | **99.9%** |
| Synthetic seed 505 after the audit changes (below) | 400 | 100% | 100% | 100% | 100% | 100% | 99.5% | 100% | 99.5% | **99.9%** |
| Synthetic seed 707, untouched, after all later fixes | 400 | 100% | 100% | 100% | 100% | 100% | 99.5% | 100% | 99.5% | **99.9%** |
| ... of which use held-out labels | 193 | | | | | | | | | 99.7% |
| Hand-written, first and only blind pass | 15 | 100% | 93.3% | 100% | 100% | 100% | 100% | 100% | 100% | **99.2%** |
| Hand-written, now | 15 | | | | | | | | | 100% |
| Supplied sample `sample_01_northwind_gbp.pdf`, via `/extract` | 1 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | **8 / 8** |

Reproduce with `python -m scripts.evaluate --count 400 --seed 505` and
`python -m scripts.evaluate --dir data/handwritten`. The slowest single
document in these runs took 228 ms (PDF parsing included), against a budget
of 1 s.

**What counts as an official result.** The brief gives its three examples as
text and JSON, not as PDFs. The "Appendix N" rows here are my own renders of
that text (`northwind_1042`, `kestrel_0311`; `unknown_vendor` follows the
shape of Example 3), scored against the brief's published answers. All three
are correct. No official PDFs or official ground-truth file were supplied, so
there is no official accuracy figure. The scorer (`scripts/evaluate.py`)
scores only fields the ground truth gives a value for, null included. A
field missing from the labels is reported as "not scored", never as correct,
and PDFs without labels are listed as not scored.

**Audit changes and their cost.** A later audit found that the fallback for
unknown total labels could take numbers from dates and IDs (the year 2026, the
5 in "AC-5") as a subtotal or tax when an invoice had no item table. Unlabelled
amounts are now used only when subtotal + tax = total holds, and never from
lines that contain a date or another field's label. On seed 505 this turned 2
correct amounts into nulls: a missed amount instead of an invented one.

**Later fixes.**
- **Payment instructions read as amounts.** "Please pay within 30 days" or
  "Please pay by 30/11/2026" could become the total. Numbers of days and
  dates are no longer read as amounts.
- **Space as thousands separator.** "1 234,56" is now read as 1234.56.
- **Seed 505 misses.** Its four remaining misses all combined an O2
  arithmetic fault with an unknown amount label, so the "must add up" rule
  could never be met. Investigating them showed two defects:
  - The totals-grid fallback never ran, because the values row was mistaken
    for a line item.
  - Candidates were de-duplicated by value, so on a zero-tax invoice the
    subtotal and total, the same number on two lines, could not both be kept
    (found on seed 606).
- **New rule.** An unlabelled amount may also be used when it is the only
  unlabelled one of the three and sits exactly in its printed slot. It is then
  returned as printed, with the O2 warning and low confidence.

Seed 505 then scored 100%, but it had been tuned on by then, so the untouched
seed 707 in the table is the number to quote. Its 4 field misses are 2
invoices where both the subtotal and the total use unknown labels on totals
that deliberately do not add up. Two unlabelled amounts that do not add up
are left empty by design rather than guessed.

**The supplied sample.** Only `sample_01_northwind_gbp.pdf` was available
(`sample_02` to `sample_05` and `ground_truth.json` were not found on this
machine). With no ground-truth file, its values were checked against what the
PDF itself prints: NW-2087, 14/10/2026, due 13/11/2026 (agrees with Net 30),
GBP, 244.75 + 48.95 = 293.70. All eight matched, with no warnings.

These numbers say the extractor handles the variation **I thought of**. They
do not predict the hidden-set score, for the reasons below.

## What I expect to break on real data

My generator and my extractor were written by the same person, so they share
my assumptions. The synthetic score is an upper bound. Likely failures:

- **Labels nobody listed**, where no arithmetic is available to rescue them. The invoice
  number and dates depend on labels more than the amounts do. A wording outside
  the vocabulary falls back to weaker rules (first unlabelled date, a "by/until" label
  for due dates).
- **Layouts that break cell splitting:** text set in very tight columns, values
  printed before their labels, or labels and values in separate PDF text
  objects that do not share a baseline.
- **PDF text-layer quirks:** ligatures, characters with no Unicode mapping,
  words split into single letters, or text drawn in an odd order. pdfplumber
  sees exactly what is in the file.
- **More than one tax, discount or shipping line** after the subtotal: the joint
  choice assumes subtotal + tax = total, so a printed shipping charge between them
  can make the arithmetic fail. The printed values are then still returned, with a warning.
- **Vendors abbreviated past recognition** ("NWT Ltd") or printed only in a
  logo image. The fuzzy match needs most of the name as text.
- **Unknown vendors with no currency printed:** the currency is guessed only
  from the sender's own block (country name, GST/MwSt labels), with
  confidence 0.4 and a warning. With no such evidence it comes back null.
- **Non-invoices titled ambiguously**, for example a "Pro forma invoice" (treated as an invoice) or
  a credit note, which is returned as all nulls like other non-invoices.
