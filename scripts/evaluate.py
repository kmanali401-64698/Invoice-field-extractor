"""Score the extractor the way the brief does: exact match per field.

    python -m scripts.evaluate --count 300 --seed 101       # fresh generated set
    python -m scripts.evaluate --dir data/handwritten       # a labelled folder

A folder needs labels.jsonl (as written by scripts/generate.py) or an
expected.json mapping each <name>.pdf (without .pdf) to its answer.
"""

import argparse
import json
import time
from collections import defaultdict
from pathlib import Path

from app.extract import FIELDS, extract
from app.layout import read_pdf


def score(predicted: dict, expected: dict) -> dict[str, bool]:
    out = {}
    for f in FIELDS:
        p, e = predicted.get(f), expected.get(f)
        if isinstance(p, float) or isinstance(e, float):
            out[f] = p is not None and e is not None and round(float(p), 2) == round(float(e), 2)
        else:
            out[f] = p == e
    return out


def load_dir(folder: Path):
    labels = folder / "labels.jsonl"
    if labels.exists():
        for line in labels.read_text("utf-8").splitlines():
            row = json.loads(line)
            yield row["file"], (folder / row["file"]).read_bytes(), row["expected"], row.get("meta", {})
        return
    for name, answer in load_answers(folder).items():
        pdf = folder / f"{name}.pdf"
        yield pdf.name, pdf.read_bytes(), answer, {}


def load_answers(folder: Path) -> dict[str, dict]:
    """expected.json or ground_truth.json -> {pdf name without .pdf: answer}.

    Accepts a mapping keyed by file name (with or without ".pdf"), or a list
    of objects naming their file under "file" or "filename" with the answer
    either inline or under "expected".
    """
    path = next((folder / n for n in ("expected.json", "ground_truth.json") if (folder / n).exists()), None)
    if path is None:
        return {}
    raw = json.loads(path.read_text("utf-8"))
    if isinstance(raw, dict):
        items = raw.items()
    else:
        items = [(row.get("file") or row.get("filename"), row.get("expected", row)) for row in raw]
    return {str(name).removesuffix(".pdf"): answer for name, answer in items}


def run(samples, show: int = 25) -> dict[str, float]:
    per_field = defaultdict(int)
    by_meta: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    failures = []
    n, slowest = 0, 0.0
    for name, pdf, expected, meta in samples:
        t = time.perf_counter()
        predicted = extract(read_pdf(pdf))
        slowest = max(slowest, time.perf_counter() - t)
        result = score(predicted, expected)
        n += 1
        for f, ok in result.items():
            per_field[f] += ok
        hits = sum(result.values())
        for key in ("layout", "lang", "date_style", "amount_style", "currency_mode", "due_mode", "kind"):
            if key in meta:
                cell = by_meta[(key, str(meta[key]))]
                cell[0] += hits
                cell[1] += len(FIELDS)
        for key in ("holdout_labels", "vendor_variant", "arith_error", "distractor_date", "known"):
            if key in meta:
                cell = by_meta[(key, "yes" if meta[key] is True or isinstance(meta[key], list) else str(meta[key]))]
                cell[0] += hits
                cell[1] += len(FIELDS)
        for f, ok in result.items():
            if not ok:
                failures.append((name, f, predicted.get(f), expected.get(f), meta))

    if not n:
        print("no labelled documents found")
        return {}
    print(f"\n{n} documents, slowest {slowest * 1000:.0f} ms\n")
    print(f"{'field':<16}{'accuracy':>9}")
    for f in FIELDS:
        print(f"{f:<16}{per_field[f] / n:>9.1%}")
    overall = sum(per_field.values()) / (n * len(FIELDS))
    print(f"{'ALL FIELDS':<16}{overall:>9.1%}")

    print("\nfield accuracy by variation (fields correct / fields scored)")
    for (key, val), (ok, total) in sorted(by_meta.items()):
        print(f"  {key:<16}{val:<22}{ok / total:>7.1%}  ({total // len(FIELDS)} docs)")

    if failures and show:
        print(f"\nfirst {min(show, len(failures))} of {len(failures)} misses:")
        for name, f, p, e, meta in failures[:show]:
            hint = meta.get("labels", {}) if meta else {}
            print(f"  {name:<34}{f:<15} got {p!r:<26} want {e!r}  {hint if f != 'vendor' else meta.get('vendor_variant', '')}")
    return {f: per_field[f] / n for f in FIELDS} | {"overall": overall}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path)
    ap.add_argument("--count", type=int, default=300)
    ap.add_argument("--seed", type=int, default=101)
    ap.add_argument("--show", type=int, default=25)
    args = ap.parse_args()
    if args.dir:
        run(load_dir(args.dir), args.show)
    else:
        from scripts.generate import generate

        run(generate(args.count, args.seed), args.show)


if __name__ == "__main__":
    main()
