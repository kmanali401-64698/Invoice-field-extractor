# Data and Evaluation

## 1. Data Sources

The brief supplies no training or test invoices, only reference material.
Every test document here was made for this project. None is a real business
invoice or official Bruviti data.

**Reference material from the brief (not a dataset).** Appendix M lists the six
vendors. Their country decides the day/month order of ambiguous dates, and
their currency is the fallback when none is printed:

| Vendor | Country | Currency |
|---|---|---|
| Northwind Traders | United Kingdom | GBP |
| Blue Harbour Logistics | United Kingdom | GBP |
| Kestrel Components | United States | USD |
| Meridian Industrial | Germany | EUR |
| Sakura Precision | Japan | JPY |
| Pinecrest Packaging | India | INR |

Appendix N gives two example invoices as text, with expected outputs, and
Appendix O the business rules O1 to O5.

**Test invoices:**
1. **Synthetic invoices** made by `scripts/generate.py`.
2. **15 hand-authored invoices** in `data/handwritten/`.
3. **Two sample PDFs generated with assistance from ChatGPT**, kept outside
   the repository: `sample_01_northwind_gbp.pdf` and
   `sample_invoice_brightstar_gbp.pdf`.
4. **Small test fixtures** written inside the unit tests in `tests/`.

## 2. Data Generation and Organization

**`scripts/generate.py`** builds random invoices, renders them to PDF with
`fpdf2`, and keeps the correct answer for each one. A seed makes a run
reproducible, and the PDFs are made in memory rather than stored. It varies:
- **vendor:** the six known ones, or unknown companies, including look-alikes
  such as "Northgate Supplies" that must not match;
- **printed vendor name:** case, suffixes, "Harbor"/"Harbour", one-letter typos;
- **layout:** 7 layouts, with 6 to 12 label wordings per field in English,
  German and Japanese;
- **dates:** country-specific formats, 40% of them with an ambiguous day and
  month; payment terms versus printed due dates;
- **amounts and currency:** formats 1,234.56 / 1.234,56 / 1,23,456.00 /
  ¥45,000, with the currency printed as a code, a symbol, or not at all;
- **traps:** tax types, distractors such as PO numbers and an item column
  headed "Total", non-invoices (quotation, delivery note, statement), and
  totals that deliberately don't add up.

Some label wordings are deliberately missing from the extractor's vocabulary,
to stand in for labels it has never seen.

**`data/handwritten/`** holds 15 invoices written individually as `.txt` files,
in layouts and wording the generator does not produce. `scripts/render_text.py`
renders each one to a PDF, and `expected.json` holds the correct value of all
eight fields for each. They cover:
- both Appendix N examples, and an unknown vendor shaped like Example 3;
- German decimal commas, yen without decimals, and Indian lakh grouping;
- a delivery note, a quotation and a statement;
- totals that don't add up, no printed currency, and a terms/due-date
  conflict;
- a misspelt vendor name.

**The ChatGPT samples** are a Northwind invoice with Net 30 and a printed due
date, and an invoice from an unknown vendor (Brightstar) whose customer is
named "Northwind Services Ltd". They have no ground-truth file.

## 3. Testing and Evaluation

`scripts/evaluate.py` scores the eight fields separately (vendor,
invoice_number, invoice_date, due_date, currency, subtotal, tax, total),
using the brief's exact-match-per-field metric:
- strings and ISO dates must match exactly; amounts must match after rounding
  to 2 decimals;
- an expected `null` must be `null`;
- a field missing from the ground truth is reported as not scored, never as
  correct.

It prints per-field and overall accuracy and lists every miss.

```bash
python -m scripts.evaluate --dir data/handwritten
python -m scripts.evaluate --count 400 --seed 1001
```

Results from those two commands, run on 14 October 2026:

| Set | Fields correct |
|---|---|
| Hand-authored (15 invoices) | 120 / 120 |
| Synthetic, seed 1001 (400 invoices) | 3199 / 3200 |
| ChatGPT samples (2), against the values printed on them | 16 / 16 |

The one synthetic miss is an unknown vendor with no currency printed; the
extractor returns null rather than guessing.

The pytest suite (`tests/`) checks single rules with small fixtures: number
and date parsing, vendor matching, each Appendix O rule, and a regression case
for every fixed bug. The API tests upload the hand-authored PDFs to
`/extract`, and `tests/test_generated.py` fails if a fresh batch of synthetic
invoices drops below 95% field accuracy.

These results show the extractor handles the variation that was anticipated.
The hand-authored invoices and the generator were written knowing how the
extractor works, and the hand-authored set was also used to fix bugs; its
first blind pass was 119/120. Passing tests is not a measure of accuracy on
the brief's hidden invoices.

## 4. Limitations

Synthetic data cannot represent every real invoice, so real accuracy will be
lower than the figures above. Likely failures:
- **Unfamiliar labels or layouts,** especially for the invoice number and
  dates. Amounts are protected by the subtotal + tax = total check.
- **Formats the parser does not cover:** two-digit year-first dates
  (`26.09.03`), amounts in brackets as negatives, "1 234.56".
- **Vendor names abbreviated past recognition,** or printed only in a logo.
- **Extra amount lines** (shipping, discounts, several taxes without a total
  line). These give a "does not add up" warning.
- **Missing or conflicting information.** Values are left null or flagged
  rather than guessed.
- **Malformed or encrypted PDFs.** These return empty fields with a warning.

Scanned and handwritten invoices are outside the brief's scope. No scanned
test data exists, and nothing here measures how they are read.

## 5. Missing Data and Evaluation Limitations

- `sample_02_kestrel_usd.pdf` to `sample_05_sakura_jpy.pdf`, their
  `ground_truth.json`, and the `data/samples/` folder are not present. The test
  that scores them (`test_supplied_samples_match_ground_truth`) is skipped, and
  no result is claimed for them.
- The two ChatGPT samples have no ground truth and were only checked against
  their printed values.
- The brief's hidden test invoices are not available, so the score that counts
  for grading cannot be measured here.
