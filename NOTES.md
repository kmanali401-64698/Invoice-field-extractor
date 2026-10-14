# Notes

The service takes one digital supplier invoice PDF and returns eight fields:
vendor, invoice number, invoice date, due date, currency, subtotal, tax and
total. Each comes with a confidence (0 to 1), plus warnings for anything a
person should check. Extraction is rule-based, with no model and no network
call at request time. Run it with `bash start.sh` (`start.ps1` on Windows) and
open http://localhost:8000; the README has the details.

## Decisions

**Rules instead of a trained model.** There is no training data, and a model
trained on my own synthetic invoices would mostly learn my generator. Rules
built on how invoices are written (a label next to its value, totals that add
up) carry over to new layouts, and each answer can be explained.

**Keep the layout.** Plain PDF text loses columns, so `layout.py` keeps each
word's position and splits a line into cells wherever the gap is wider than a
space. A value is looked for after its label, in the cell to the right, or in
the cell below (a row of labels over a row of values).

**Pick the amounts together.** Every labelled number becomes a scored
candidate, and subtotal, tax and total are chosen as a set. A set that adds up
(within 0.01) gets a big bonus, which stops a line-item column headed "Total"
from winning. Printed values that don't add up are returned as printed, with a
warning (rule O2). A number with no known label is used only when the totals
then add up, or when it sits in its exact slot below the tax line. Days
("within 30 days"), dates and IDs are never read as amounts.

**Ambiguous dates.** `03/09/2026` is kept as two possible dates. A date on the
same invoice that can only be read one way (like 25/09) decides first;
otherwise the vendor's country does (month-first for the US, day-first for the
rest). I always warn when a date was ambiguous, although the brief's Example 1
shows no warning.

**Supplier and document type.** The vendor is matched outside the bill-to
block, so a known vendor named as the customer is not taken for the supplier.
Quotations, delivery notes and statements are recognised by their title, since
a delivery note often prints "Invoice No" as a reference. For those, every
field except the vendor is null.

**Confidence** is a ranking signal, not a calibrated probability. It reflects
label strength and position, rises when the arithmetic checks out, and drops
for an ambiguous date, a currency taken from the vendor, a fuzzy vendor match
or totals that disagree. A field that wasn't found scores 0.

## Testing and limits

The pytest suite runs offline and passes on Windows. An earlier full run also
passed in a Linux container, using a copy of the project folder rather than a
fresh `git clone`, which has not been tested. Accuracy was
measured on hand-authored and generated invoices made for this project, so the
DATA.md figures are an upper bound, not a real-world result. A single digital
invoice takes about 0.1 s through the API on my laptop.

Labels outside the vocabulary can still be missed, mostly for invoice numbers
and dates. A PDF holding several invoices is flagged, not split. Long PDFs
cost about 0.1 s per page.

## What I cut

- **Scanned invoices** (out of scope in the brief). There is optional
  Tesseract OCR for pages with no text layer, but it takes about 2 s per page
  and was only tried on clean renders, not real scans.
- **Line items**, because they aren't in the response schema.
- **Calibrated confidence and learned label weights.** Both need real labelled
  invoices; on synthetic data they would fit my generator.

## What I would do next

1. Score 50 to 100 real invoices from the six vendors. That is the only number
   that would predict the hidden-set score.
2. Use font and position (bold, right-aligned, bottom of page) to rank total
   candidates.
3. Calibrate confidence on those real invoices and set a review threshold.
