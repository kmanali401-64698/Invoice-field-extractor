# AI tools used

| Tool | Used for |
|---|---|
| Claude Code (Anthropic, model Claude Opus 5.5), in the Claude desktop app | Reading the brief with me and planning the approach; writing most of the first drafts of the code in `app/`, the synthetic invoice generator (`scripts/generate.py`), the evaluation script, the tests and these Markdown files; running the tests and the evaluation and debugging the failures they showed; checking that the service starts from a fresh copy and that the page at `/` renders. |
| Claude Code, second session (audit) | Auditing the project against the brief: running the tests and the live endpoint, testing my supplied sample PDF, and fixing what that showed. The fixes were `start.sh` failing on Windows, a customer name read as the supplier, numbers from dates read as amounts, silent invalid dates, and an error message on the page. It also added regression tests and updated these documents. |
| Claude Code, later sessions (bug fixing) | Writing a read-only status report, then fixing what it and the generated-data misses showed: payment instructions read as totals, space-separated thousands, a bare number after a terms label, dot leaders in warnings, the totals-grid fallback, unknown amount labels on invoices whose totals disagree, and zero-tax invoices. It also added regression tests for each and corrected these documents. |
| Claude Code, OCR session | Adding optional Tesseract OCR for scanned pages in `layout.py` (page detection, rendering, pixel-to-point conversion), the OCR warnings and confidence scaling in `extract.py`, `tests/test_ocr.py`, and the README installation guide. |
| Claude Code, final audit | Re-auditing against the brief; profiling the slow request (fuzzy vendor matching run twice per document) and speeding it up with identical results; fixing the evaluation scorer so that missing ground truth is not counted as correct; adding request-isolation and error-hygiene tests; verifying offline operation and the Linux fresh install in a throwaway container. |
| Antigravity | All Git and GitHub work: creating the private repository, commits, and adding the collaborator. Claude Code was told not to run any Git commands. |

## How I worked with it

- I set the constraints from the brief (no LLM or network at request time,
  under 1 s per request, port 8000, one start command) and chose a rule-based
  design over a trained model, because the brief gives no training data and the
  hidden set uses layouts we have not seen.
- The development loop was: generate invoices, score them with the brief's
  metric, read every miss, then fix the general cause rather than the single
  example. The evaluation output (per-field accuracy and a list of misses) is
  reproducible with `python -m scripts.evaluate`.
- The hand-written invoices in `data/handwritten/` were written as text by
  hand, in layouts the generator does not produce, and scored once before any
  fix was made for them (see DATA.md).
- I reviewed the code and can explain each module: how a PDF becomes lines
  of cells (`layout.py`), how labels are matched and weighted (`labels.py`),
  how candidate values are scored and the amounts chosen jointly so that
  subtotal + tax = total (`extract.py`), and how ambiguous dates are resolved
  (`dates.py`, `date_order` in `extract.py`).

No AI tool is called by the running service. Everything it does is in the
Python code in `app/`.
