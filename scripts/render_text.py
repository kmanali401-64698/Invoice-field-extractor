"""Render hand-written plain-text invoices to PDFs, one page per file.

    python -m scripts.render_text data/handwritten

Each <name>.txt becomes <name>.pdf in the same folder, set in a monospaced
font exactly as typed, the way the brief shows its Appendix N examples. A
line starting with "#! " is rendered 1.6x larger (a title), so the
title-based document-type check is exercised too.
"""

import sys
from pathlib import Path

from fpdf import FPDF

from scripts.generate import _FONT_PATHS, _first


def render(text: str) -> bytes:
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(True, margin=12)
    pdf.add_page()
    mono = _first(_FONT_PATHS["mono"])
    if mono:
        pdf.add_font("m", "", mono)
        font = "m"
    else:
        font = "courier"
        text = text.encode("latin-1", "replace").decode("latin-1")
    for line in text.splitlines():
        size = 9
        if line.startswith("#! "):
            line, size = line[3:], 15
        pdf.set_font(font, size=size)
        pdf.cell(0, size * 0.55, line, new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def main() -> None:
    folder = Path(sys.argv[1] if len(sys.argv) > 1 else "data/handwritten")
    for txt in sorted(folder.glob("*.txt")):
        txt.with_suffix(".pdf").write_bytes(render(txt.read_text("utf-8")))
        print("rendered", txt.with_suffix(".pdf"))


if __name__ == "__main__":
    main()
