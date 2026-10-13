# AI tools used

| Tool | Used for |
|---|---|
| Claude Code (Anthropic, model Claude Opus 5.5), in the Claude desktop app | Reading the brief with me and planning the approach; writing most of the first drafts of the code in `app/`, the synthetic invoice generator (`scripts/generate.py`), the evaluation script, the tests and these Markdown files; running the tests and the evaluation and debugging the failures they showed; checking that the service starts from a fresh copy and that the page at `/` renders. |
| Claude Code, second session (audit) | Auditing the project against the brief: running the tests and the live endpoint, testing my supplied sample PDF, and fixing what that showed. The fixes were `start.sh` failing on Windows, a customer name read as the supplier, numbers from dates read as amounts, silent invalid dates, and an error message on the page. It also added regression tests and updated these documents. |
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
