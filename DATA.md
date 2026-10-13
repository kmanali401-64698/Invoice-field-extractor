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
vendor, nine invoice-number labels, and no repeated warnings.

## Results (exact match per field, the brief's metric)

| Set | Docs | vendor | inv. no | inv. date | due date | currency | subtotal | tax | total | all fields |
|---|---|---|---|---|---|---|---|---|---|---|
| Synthetic seed 404 (before its 2 fixes) | 400 | 100% | 99.8% | 99.8% | 100% | 99.5% | 99.0% | 99.8% | 99.0% | **99.6%** |
| Synthetic seed 505 (first scoring, untouched) | 400 | 100% | 100% | 100% | 100% | 100% | 99.8% | 100% | 99.8% | **99.9%** |
| Synthetic seed 505 after the audit changes (below) | 400 | 100% | 100% | 100% | 100% | 100% | 99.5% | 100% | 99.5% | **99.9%** |
| ... of which use held-out labels | 193 | | | | | | | | | 99.7% |
| Hand-written, first and only blind pass | 15 | 100% | 93.3% | 100% | 100% | 100% | 100% | 100% | 100% | **99.2%** |
| Hand-written, now | 15 | | | | | | | | | 100% |
| Supplied sample `sample_01_northwind_gbp.pdf`, via `/extract` | 1 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | **8 / 8** |

Reproduce with `python -m scripts.evaluate --count 400 --seed 505` and
`python -m scripts.evaluate --dir data/handwritten`. The slowest single
document in these runs took 228 ms (PDF parsing included), against a budget
of 1 s.

**Audit changes and their cost.** A later audit found that the fallback for
unknown total labels could take numbers from dates and IDs (the year 2026, the
5 in "AC-5") as a subtotal or tax when an invoice had no item table. Unlabelled
amounts are now used only when subtotal + tax = total holds, and never from
lines that contain a date or another field's label. On seed 505 this turned 2
correct amounts into nulls: a missed amount instead of an invented one, which
is the trade-off the brief asks for.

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
