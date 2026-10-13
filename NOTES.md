# Notes: decisions, cuts, next steps

## Decisions

**Rules, not a trained model.** There is no training data, the hidden invoices
use layouts we have not seen, and every field is either labelled or tied to
other fields by arithmetic. A model trained on my own synthetic invoices would
learn my generator's habits. Rules that follow how invoices are written
(label then value, totals that add up) carry over better, and every answer can
be explained.

**Keep the layout.** Plain PDF text loses columns, so `layout.py` keeps each
word's x position and splits a line into cells wherever the gap is wider than
a space. A value is then looked for after its label, in the next cell to the
right, or in the cell below (a row of labels over a row of values).

**Candidates, then a joint choice for amounts.** Every label hit becomes a
scored candidate (label strength x where the value was found). Subtotal, tax
and total are chosen together, and a combination where subtotal + tax = total
gets a large bonus. This is what stops a line-item column headed "Total" from
winning. Unlabelled amounts below the items can stand in when a label is a
wording I never listed ("Amount owing"), but only if the three then add up, or
if it is the single unlabelled one printed exactly in its slot (subtotal, tax,
total on adjacent lines). Numbers from dates, IDs and "within 30 days" are
never used. Printed values are returned even when they don't add up (rule
O2), with a warning.

**Supplier, not customer.** The vendor is matched only outside the
bill-to / ship-to block, so an unknown supplier billing a known vendor stays
`unknown`.

**Dates keep both readings.** `03/09/2026` is parsed as two candidates. The
order is decided first by an unambiguous date on the same invoice (25/09 proves
day-first), then by the vendor's country, then (unknown vendor) by the printed
currency. Every guess is stated in `warnings`. This differs from the brief's
Example 1, which has no warning; I chose to always say when a date was ambiguous.

**Document type from the title.** A delivery note often carries "Invoice No"
as a reference, so body words are a poor signal. The largest text, or a cell
that is only a document-type word, decides (rule O4). Pro forma invoices are
treated as invoices, with a warning.

**Confidence** is the label's weight x where the value was found, plus a bonus
when the arithmetic checks out. It is lowered for an ambiguous date, a guessed
currency, a fuzzy vendor match, or totals that disagree. It is a ranking signal,
not a calibrated probability, and I have not tuned it against real data. A
field that was not found scores 0. On a non-invoice, the deliberately empty
fields score 0.9, meaning "confident this should be empty".

## What I cut, and why

- **OCR is optional:** the brief puts scans out of scope, so OCR was added
  later as an optional extra (Tesseract, in `layout.py`). It only runs on pages
  with no text layer and turns its words into the same positioned words as
  pdfplumber, so nothing downstream changed. Without Tesseract the service
  still starts. Its accuracy is untested on real scans.
- **Line items:** not in the response schema.
- **Calibrated confidence:** this needs real labelled invoices, and I have none.
- **Learned label weights** (e.g. logistic regression over label/position
  features): only worth it with real data. On synthetic data it would fit the
  generator.

## What I would do next

1. Collect 50 to 100 real invoices from these six vendors and score them. That
   is the only number that would predict the hidden-set score.
2. Use font and position features (bold, right-aligned, bottom of page) to
   rank total candidates, instead of only label words and arithmetic.
3. Calibrate confidence on that real set, and pick a review threshold (for
   example, send anything under 0.7 to the second checker).
4. Test OCR on real scanned invoices; add deskewing if scans are rotated.
