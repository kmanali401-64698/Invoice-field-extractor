"""Accuracy floor on freshly generated invoices (see scripts/generate.py, DATA.md).

The seed differs from the ones used while developing, and the floor is set
below the measured score so the test catches regressions, not noise.
"""

from scripts.evaluate import score
from scripts.generate import generate

from app.extract import FIELDS, extract
from app.layout import read_pdf


def test_generated_invoices_accuracy_floor():
    correct = total = 0
    for _, pdf, expected, _ in generate(count=40, seed=31337):
        result = score(extract(read_pdf(pdf)), expected)
        correct += sum(result.values())
        total += len(FIELDS)
    assert correct / total >= 0.95


def test_generated_non_invoices_are_all_null():
    for _, pdf, expected, meta in generate(count=120, seed=4242):
        if meta["kind"] == "invoice":
            continue
        got = extract(read_pdf(pdf))
        assert all(got[f] is None for f in FIELDS[1:]), meta
