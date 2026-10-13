"""Synthetic invoice PDFs with known answers.

    python -m scripts.generate --count 300 --seed 7 --out data/generated

Writes <id>.pdf files and labels.jsonl (one {"file", "expected", "meta"} per
line). Every random choice that matters (layout, label wording, date and
number format, how the vendor name is printed, injected faults) is recorded
in "meta", so a failure can be traced to the variation that caused it.

Labels marked HOLDOUT below are deliberately missing from the extractor's
vocabulary (app/labels.py). They stand in for "wording we have not seen" and
are reported separately by scripts/evaluate.py.
"""

import argparse
import json
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from fpdf import FPDF

# ------------------------------------------------------------------ fonts

_FONT_PATHS = {
    "regular": [
        r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/Library/Fonts/Arial Unicode.ttf",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    ],
    "bold": [
        r"C:\Windows\Fonts\arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
    "mono": [
        r"C:\Windows\Fonts\cour.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ],
    "cjk": [r"C:\Windows\Fonts\YuGothM.ttc", r"C:\Windows\Fonts\msgothic.ttc"],
}


def _first(paths: list[str]) -> str | None:
    return next((p for p in paths if Path(p).exists()), None)


class Fonts:
    """Unicode TrueType fonts when the machine has them; PDF core fonts otherwise.

    Core fonts only cover Latin-1, so without a TTF the generator prints
    EUR / Rs. instead of the euro and rupee signs, and no Japanese text.
    """

    def __init__(self, pdf: FPDF, need_cjk: bool = True) -> None:
        self.unicode = False
        self.cjk = False
        reg, bold, mono, cjk = (_first(_FONT_PATHS[k]) for k in ("regular", "bold", "mono", "cjk"))
        if not need_cjk:
            cjk = None  # the CJK font is large and slow to embed; load it only when used
        if reg:
            pdf.add_font("u", "", reg)
            pdf.add_font("u", "B", bold or reg)
            self.unicode = True
        if mono:
            pdf.add_font("m", "", mono)
        if cjk:
            pdf.add_font("j", "", cjk, collection_font_number=0)
            self.cjk = True
        self.sans = "u" if reg else "helvetica"
        self.mono = "m" if mono else "courier"


# ------------------------------------------------------------------ vocabulary

@dataclass(frozen=True)
class VendorDef:
    name: str
    country: str
    currency: str
    suffixes: tuple[str, ...]
    addresses: tuple[str, ...]
    id_formats: tuple[str, ...]


KNOWN = [
    VendorDef("Northwind Traders", "UK", "GBP", ("Ltd", "Limited", "Ltd.", "plc", ""),
              ("14 Quay Street, Bristol BS1 4DB, United Kingdom", "Unit 3, Harbour Road, Bristol BS1 6XY", "14 Quay St | Bristol | UK"),
              ("NW-{n4}", "NW{n5}", "INV-NW-{n4}", "NWT/{y}/{n3}")),
    VendorDef("Blue Harbour Logistics", "UK", "GBP", ("Ltd", "Limited", "LTD", ""),
              ("Dock 7, Albert Quay, Liverpool L3 4AF, United Kingdom", "Albert Quay, Liverpool, England", "Dock 7 Liverpool L3 4AF"),
              ("BHL-{n5}", "BH/{y}/{n4}", "{n6}", "BHL{n4}-{a}")),
    VendorDef("Kestrel Components", "US", "USD", ("Inc", "Inc.", "LLC", "Corp.", ""),
              ("880 Industrial Pkwy, Dayton OH 45402, USA", "880 Industrial Parkway, Dayton, Ohio 45402", "PO Box 4410, Dayton, OH"),
              ("KC-{n4}", "{n5}", "K{n6}", "KC{y}-{n3}")),
    VendorDef("Meridian Industrial", "DE", "EUR", ("GmbH", "GmbH & Co. KG", ""),
              ("Hafenstrasse 22, 20457 Hamburg, Germany", "Hafenstraße 22, 20457 Hamburg, Deutschland", "Hafenstr. 22 · 20457 Hamburg"),
              ("RE-{y}-{n4}", "MI{n6}", "{y}{n4}", "R-{n5}")),
    VendorDef("Sakura Precision", "JP", "JPY", ("KK", "K.K.", "Co., Ltd.", "Corporation", ""),
              ("2-8-1 Shibaura, Minato-ku, Tokyo 108-0023, Japan", "Minato-ku, Tokyo, Japan", "2-8-1 Shibaura, Tokyo"),
              ("SP-{n5}", "{y}-{n4}", "SKR{n4}", "SP{n6}")),
    VendorDef("Pinecrest Packaging", "IN", "INR", ("Pvt Ltd", "Private Limited", "Pvt. Ltd.", ""),
              ("Plot 41, MIDC Bhosari, Pune 411026, India", "Plot 41, MIDC, Pune, Maharashtra", "Pune 411026, India"),
              ("PP/{y}-{yy2}/{n3}", "PCP-{n4}", "INV{n5}", "PP{n4}")),
]
# Unknown vendors, including near-misses that must NOT match a known one.
UNKNOWN = [
    VendorDef("Orchid Office Supplies", "IN", "INR", ("Pvt Ltd",), ("Bandra West, Mumbai 400050, India",), ("{n4}", "OOS-{n3}")),
    VendorDef("Harbourside Catering", "UK", "GBP", ("Ltd",), ("Pier Head, Swansea SA1 1AA",), ("HC{n4}",)),
    VendorDef("Northgate Supplies", "UK", "GBP", ("Ltd",), ("8 Mill Lane, Leeds LS1 2AB, UK",), ("NG-{n4}",)),
    VendorDef("Blue Ridge Freight", "US", "USD", ("Inc",), ("12 Main St, Asheville NC 28801, USA",), ("BR{n5}",)),
    VendorDef("Kessler Werkzeuge", "DE", "EUR", ("GmbH",), ("Industriestr. 5, 70565 Stuttgart",), ("KW-{n4}",)),
    VendorDef("Sakura Foods", "JP", "JPY", ("KK",), ("Osaka 530-0001, Japan",), ("SF{n4}",)),
    VendorDef("Meridian Consulting", "US", "USD", ("LLC",), ("400 Market St, Philadelphia PA",), ("MC-{n4}",)),
]
BUYER = ["Bruviti Services Pvt Ltd", "Bruviti Services Private Limited", "BRUVITI SERVICES PVT LTD"]
BUYER_ADDR = ["Kharadi, Pune 411014, India", "EON IT Park, Pune", ""]

ITEMS = [
    "Pallet wrap, 500mm", "Corrugated boxes, large", "Packing tape, brown", "Bearing kit 6204-2RS",
    "Drive belt A-42", "Shipping", "Hydraulic hose 1/2in", "Steel bracket M8", "Freight, Hamburg-Pune",
    "Customs clearance", "Precision shaft 20mm", "Linear guide rail", "Labour (hours)", "Calibration service",
    "Stretch film, 23 micron", "Bubble wrap roll", "Warehousing, September", "Handling charges",
    "Spare parts kit", "Thermal labels 100x150", "Fasteners assorted", "Courier charges",
]

# field -> list of (label, holdout?)
EN = {
    "number": [("Invoice No:", 0), ("Invoice Number", 0), ("Invoice #", 0), ("Inv. No.", 0), ("Reference #", 0),
               ("Invoice No.", 0), ("INVOICE NO", 0), ("Bill No:", 0), ("Document No.", 0), ("Our ref:", 1), ("Voucher No.", 1)],
    "date": [("Invoice Date:", 0), ("Date:", 0), ("Dated", 0), ("Date of issue", 0), ("Issue date", 0),
             ("Invoice date", 0), ("Billing Date", 0), ("Tax point", 0), ("Inv. Dt.", 1), ("Raised on", 1)],
    "due": [("Due Date:", 0), ("Payment due", 0), ("Due by", 0), ("Pay by", 0), ("Date due", 0),
            ("Payable by", 0), ("Settle by", 1)],
    "terms": [("Terms", 0), ("Payment terms", 0), ("Terms:", 0)],
    "subtotal": [("Subtotal", 0), ("Sub total", 0), ("Sub-Total", 0), ("Net amount", 0), ("Total before tax", 0),
                 ("Net Total", 0), ("Total excl. VAT", 0), ("Goods total", 0), ("Amount before tax", 0), ("Value of goods", 1)],
    "total": [("Total", 0), ("Amount Due", 0), ("Balance Due", 0), ("Total Due", 0), ("Grand Total", 0),
              ("Amount Payable", 0), ("Invoice Total", 0), ("TOTAL", 0), ("Total incl. VAT", 0), ("Please pay", 0),
              ("Net payable", 1), ("Amount owing", 1)],
}
DE = {
    "number": [("Rechnungsnummer", 0), ("Rechnung Nr.", 0), ("Rechnungs-Nr.", 0), ("Invoice No.", 0), ("Beleg-Nr.", 1)],
    "date": [("Rechnungsdatum", 0), ("Datum", 0), ("Invoice date", 0), ("Ausstellungsdatum", 0)],
    "due": [("Fällig am", 0), ("Zahlbar bis", 0), ("Fälligkeitsdatum", 0), ("Due date", 0)],
    "terms": [("Zahlungsbedingungen", 0), ("Zahlungsziel", 0), ("Terms", 0)],
    "subtotal": [("Nettobetrag", 0), ("Zwischensumme", 0), ("Summe netto", 0), ("Subtotal", 0), ("Warenwert", 1)],
    "total": [("Gesamtbetrag", 0), ("Rechnungsbetrag", 0), ("Bruttobetrag", 0), ("Zu zahlen", 0), ("Total", 0), ("Endsumme", 1)],
}
JA = {
    "number": [("請求書番号", 0), ("請求番号", 0), ("Invoice No.", 0)],
    "date": [("請求日", 0), ("発行日", 0), ("Issue date", 0)],
    "due": [("お支払期限", 0), ("支払期限", 0), ("Payment due", 0)],
    "terms": [("Terms", 0)],
    "subtotal": [("小計", 0), ("Subtotal", 0)],
    "total": [("合計金額", 0), ("ご請求金額", 0), ("Total", 0), ("合計", 0)],
}

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]
DE_MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
             "September", "Oktober", "November", "Dezember"]

DATE_STYLES = {
    "UK": ["dd/mm/yyyy", "dd/mm/yy", "d Month yyyy", "dd-Mon-yyyy", "dd.mm.yyyy", "yyyy-mm-dd", "Mon d, yyyy"],
    "US": ["m/d/yy", "mm/dd/yyyy", "Month d, yyyy", "Mon d yyyy", "yyyy-mm-dd", "mm-dd-yyyy"],
    "DE": ["dd.mm.yyyy", "d. Monat yyyy", "yyyy-mm-dd", "dd/mm/yyyy", "dd.mm.yy"],
    "JP": ["yyyy.mm.dd", "yyyy/mm/dd", "yyyy年m月d日", "dd.mm.yyyy", "d Mon yyyy"],
    "IN": ["dd/mm/yyyy", "dd-mm-yyyy", "dd-Mon-yyyy", "d Month yyyy", "dd.mm.yyyy"],
}


def fmt_date(d: date, style: str) -> str:
    return {
        "dd/mm/yyyy": f"{d.day:02d}/{d.month:02d}/{d.year}",
        "dd/mm/yy": f"{d.day:02d}/{d.month:02d}/{d.year % 100:02d}",
        "d Month yyyy": f"{d.day} {MONTHS[d.month - 1]} {d.year}",
        "dd-Mon-yyyy": f"{d.day:02d}-{MONTHS[d.month - 1][:3]}-{d.year}",
        "dd.mm.yyyy": f"{d.day:02d}.{d.month:02d}.{d.year}",
        "dd.mm.yy": f"{d.day:02d}.{d.month:02d}.{d.year % 100:02d}",
        "yyyy-mm-dd": d.isoformat(),
        "Mon d, yyyy": f"{MONTHS[d.month - 1][:3]} {d.day}, {d.year}",
        "m/d/yy": f"{d.month}/{d.day}/{d.year % 100:02d}",
        "mm/dd/yyyy": f"{d.month:02d}/{d.day:02d}/{d.year}",
        "Month d, yyyy": f"{MONTHS[d.month - 1]} {d.day}, {d.year}",
        "Mon d yyyy": f"{MONTHS[d.month - 1][:3]} {d.day} {d.year}",
        "mm-dd-yyyy": f"{d.month:02d}-{d.day:02d}-{d.year}",
        "d. Monat yyyy": f"{d.day}. {DE_MONTHS[d.month - 1]} {d.year}",
        "yyyy.mm.dd": f"{d.year}.{d.month:02d}.{d.day:02d}",
        "yyyy/mm/dd": f"{d.year}/{d.month:02d}/{d.day:02d}",
        "yyyy年m月d日": f"{d.year}年{d.month}月{d.day}日",
        "dd-mm-yyyy": f"{d.day:02d}-{d.month:02d}-{d.year}",
        "d Mon yyyy": f"{d.day} {MONTHS[d.month - 1][:3]} {d.year}",
    }[style]


def fmt_amount(x: Decimal, style: str, jpy: bool) -> str:
    if jpy:
        n = int(x)
        return f"{n:,}" if style != "plain" else str(n)
    if style == "de":
        s = f"{x:,.2f}"
        return s.replace(",", "X").replace(".", ",").replace("X", ".")
    if style == "in":
        whole, frac = f"{x:.2f}".split(".")
        if len(whole) > 3:
            head, tail = whole[:-3], whole[-3:]
            groups = []
            while len(head) > 2:
                groups.insert(0, head[-2:])
                head = head[:-2]
            whole = ",".join([head, *groups, tail]) if head else ",".join([*groups, tail])
        return f"{whole}.{frac}"
    if style == "plain":
        return f"{x:.2f}"
    return f"{x:,.2f}"


SYMBOL = {"GBP": "£", "USD": "$", "EUR": "€", "JPY": "¥", "INR": "₹"}


def q2(x: Decimal, jpy: bool) -> Decimal:
    return x.quantize(Decimal("1") if jpy else Decimal("0.01"), rounding=ROUND_HALF_UP)


# ------------------------------------------------------------------ one document


@dataclass
class Doc:
    kind: str  # invoice | quotation | delivery note | statement
    vendor: VendorDef
    known: bool
    vendor_print: str
    number: str
    inv_date: date
    due_printed: date | None
    terms_days: int | None
    terms_text: str | None
    items: list[tuple[str, int, Decimal, Decimal]]
    subtotal: Decimal
    tax_lines: list[tuple[str, Decimal]]
    total: Decimal
    lang: dict
    date_style: str
    amount_style: str
    currency_mode: str  # code | symbol | none
    layout: str
    meta: dict = field(default_factory=dict)

    @property
    def jpy(self) -> bool:
        return self.vendor.currency == "JPY"

    def money(self, x: Decimal, with_currency: bool = False) -> str:
        s = fmt_amount(x, self.amount_style, self.jpy)
        if not with_currency or self.currency_mode == "none":
            return s
        if self.currency_mode == "code":
            return f"{self.vendor.currency} {s}"
        return f"{SYMBOL[self.vendor.currency]}{s}" if self.vendor.currency != "INR" else f"₹ {s}"

    def date(self, d: date) -> str:
        return fmt_date(d, self.date_style)

    def expected(self) -> dict:
        vendor = self.vendor.name if self.known else "unknown"
        if self.kind != "invoice":
            return {"vendor": vendor, **dict.fromkeys(
                ["invoice_number", "invoice_date", "due_date", "currency", "subtotal", "tax", "total"])}
        if self.due_printed:
            due = self.due_printed.isoformat()
        elif self.terms_days is not None:
            due = (self.inv_date + timedelta(days=self.terms_days)).isoformat()
        else:
            due = None
        return {
            "vendor": vendor,
            "invoice_number": self.number,
            "invoice_date": self.inv_date.isoformat(),
            "due_date": due,
            "currency": self.vendor.currency,
            "subtotal": float(self.subtotal),
            "tax": float(sum((a for _, a in self.tax_lines), Decimal(0))),
            "total": float(self.total),
        }


def _typo(word: str, rng: random.Random) -> str:
    if len(word) < 5:
        return word
    i = rng.randrange(1, len(word) - 1)
    op = rng.choice(["drop", "swap", "double"])
    if op == "drop":
        return word[:i] + word[i + 1 :]
    if op == "swap":
        return word[:i] + word[i + 1] + word[i] + word[i + 2 :]
    return word[:i] + word[i] + word[i:]


def print_vendor(v: VendorDef, rng: random.Random, meta: dict) -> str:
    words = v.name.split()
    if v.name == "Blue Harbour Logistics" and rng.random() < 0.35:
        words[1] = "Harbor"
        meta["vendor_variant"] = "us_spelling"
    if rng.random() < 0.15:
        j = rng.randrange(len(words))
        words[j] = _typo(words[j], rng)
        meta["vendor_variant"] = "typo"
    name = " ".join(words)
    suffix = rng.choice(v.suffixes)
    if suffix:
        name = f"{name} {suffix}"
    if rng.random() < 0.4:
        name = name.upper()
    return name


def make_id(fmt: str, rng: random.Random, year: int) -> str:
    return fmt.format(
        n3=f"{rng.randrange(1, 999):03d}", n4=f"{rng.randrange(1, 9999):04d}",
        n5=f"{rng.randrange(10000, 99999)}", n6=f"{rng.randrange(100000, 999999)}",
        y=year, yy2=f"{(year + 1) % 100:02d}", a=rng.choice("ABCDEFGH"),
    )


def make_doc(rng: random.Random, fonts: Fonts) -> Doc:
    meta: dict = {}
    known = rng.random() > 0.1
    v = rng.choice(KNOWN if known else UNKNOWN)
    kind = "invoice" if rng.random() > 0.07 else rng.choice(["quotation", "delivery note", "statement"])
    jpy = v.currency == "JPY"

    if v.country == "DE" and rng.random() < 0.6:
        lang, lang_name = DE, "de"
    elif v.country == "JP" and fonts.cjk and rng.random() < 0.35:
        lang, lang_name = JA, "ja"
    else:
        lang, lang_name = EN, "en"
    meta["lang"] = lang_name

    styles = DATE_STYLES[v.country]
    if lang_name != "ja" or not fonts.cjk:
        styles = [s for s in styles if "年" not in s]
    date_style = rng.choice(styles)
    if lang_name == "ja":
        date_style = rng.choice(["yyyy年m月d日", "yyyy/mm/dd", "yyyy.mm.dd"])
    meta["date_style"] = date_style

    if v.country == "DE":
        amount_style = rng.choice(["de", "de", "de", "en"])
    elif v.country == "IN":
        amount_style = rng.choice(["in", "en", "plain"])
    else:
        amount_style = rng.choice(["en", "en", "plain"])
    meta["amount_style"] = amount_style

    currency_mode = rng.choices(["code", "symbol", "none"], [0.45, 0.45, 0.1])[0]
    if not fonts.unicode and currency_mode == "symbol" and v.currency in ("EUR", "INR"):
        currency_mode = "code"
    meta["currency_mode"] = currency_mode

    inv_date = date(2026, 1, 1) + timedelta(days=rng.randrange(0, 365))
    if rng.random() < 0.4:  # make day <= 12 so day/month order is ambiguous
        inv_date = inv_date.replace(day=rng.randrange(1, 13))
    meta["ambiguous_date"] = inv_date.day <= 12 and inv_date.day != inv_date.month

    terms_days = None
    due_printed = None
    mode = rng.choices(["date", "terms", "both", "both_conflict", "none"], [0.35, 0.3, 0.15, 0.05, 0.15])[0]
    meta["due_mode"] = mode
    days = rng.choice([7, 14, 15, 30, 30, 30, 45, 60, 90])
    if mode in ("terms", "both", "both_conflict"):
        terms_days = days
    if mode in ("date", "both"):
        due_printed = inv_date + timedelta(days=days)
    if mode == "both_conflict":
        due_printed = inv_date + timedelta(days=days + rng.choice([-5, 1, 10]))
    terms_text = None
    if terms_days is not None:
        if lang_name == "de":
            terms_text = rng.choice([f"{terms_days} Tage netto", f"Zahlbar innerhalb von {terms_days} Tagen", f"Net {terms_days}"])
        else:
            terms_text = rng.choice([f"Net {terms_days}", f"{terms_days} days", f"Due in {terms_days} days",
                                     f"Payment within {terms_days} days of invoice", f"NET{terms_days}"])

    items = []
    for _ in range(rng.randint(1, 7)):
        qty = rng.randint(1, 50)
        price = Decimal(rng.randrange(100, 900000 if jpy else 50000)) / (1 if jpy else 100)
        if jpy:
            price = Decimal(rng.randrange(100, 20000))
        items.append((rng.choice(ITEMS), qty, price, q2(price * qty, jpy)))
    subtotal = sum((a for *_, a in items), Decimal(0))

    tax_lines: list[tuple[str, Decimal]] = []
    if v.country == "UK":
        rate = rng.choice([20, 20, 20, 5])
        tax_lines = [(rng.choice([f"VAT {rate}%", f"VAT @ {rate}%", f"VAT ({rate}%)", "VAT", "Total VAT"]), q2(subtotal * rate / 100, jpy))]
    elif v.country == "US":
        rate = Decimal(rng.choice(["7.25", "6", "8.875", "5.5", "0"]))
        tax_lines = [(rng.choice([f"Sales tax {rate}%", "Sales Tax", f"Tax ({rate}%)", "Tax"]), q2(subtotal * rate / 100, jpy))]
    elif v.country == "DE":
        label = rng.choice(["MwSt. 19%", "USt. 19%", "zzgl. 19% MwSt.", "Umsatzsteuer 19%"]) if lang_name == "de" else rng.choice(["VAT 19%", "VAT"])
        tax_lines = [(label, q2(subtotal * Decimal("0.19"), jpy))]
    elif v.country == "JP":
        label = rng.choice(["消費税 (10%)", "消費税"]) if lang_name == "ja" else rng.choice(["Consumption tax 10%", "Tax (10%)", "JCT 10%"])
        tax_lines = [(label, q2(subtotal * Decimal("0.10"), jpy))]
    else:
        if rng.random() < 0.6:
            half = q2(subtotal * Decimal("0.09"), jpy)
            tax_lines = [("CGST @ 9%", half), ("SGST @ 9%", half)]
        else:
            tax_lines = [(rng.choice(["IGST @ 18%", "GST 18%", "IGST 18%"]), q2(subtotal * Decimal("0.18"), jpy))]
    meta["tax_labels"] = [t for t, _ in tax_lines]
    total = subtotal + sum((a for _, a in tax_lines), Decimal(0))
    if rng.random() < 0.05:
        total += rng.choice([Decimal("1"), Decimal("10")] if jpy else [Decimal("1.00"), Decimal("-0.50"), Decimal("10")])
        meta["arith_error"] = True

    number = make_id(rng.choice(v.id_formats), rng, inv_date.year)
    vendor_print = print_vendor(v, rng, meta)
    layout = rng.choice(["classic", "grid", "sidebar", "oneline", "prose", "totals_grid", "mono"])
    meta["layout"] = layout

    return Doc(kind, v, known, vendor_print, number, inv_date, due_printed, terms_days, terms_text, items,
               subtotal, tax_lines, total, lang, date_style, amount_style, currency_mode, layout, meta)


# ------------------------------------------------------------------ rendering


def pick(doc: Doc, rng: random.Random, key: str) -> str:
    label, holdout = rng.choice(doc.lang[key])
    if holdout:
        doc.meta.setdefault("holdout_labels", []).append(label)
    doc.meta.setdefault("labels", {})[key] = label
    return label


TITLES = {
    "invoice": ["INVOICE", "Invoice", "TAX INVOICE", "Tax Invoice", "Commercial Invoice"],
    "quotation": ["QUOTATION", "Quotation", "Quote"],
    "delivery note": ["DELIVERY NOTE", "Delivery Note", "Packing Slip"],
    "statement": ["STATEMENT OF ACCOUNT", "Statement"],
}
DE_TITLES = {"invoice": ["RECHNUNG", "Rechnung"], "quotation": ["ANGEBOT"], "delivery note": ["LIEFERSCHEIN"], "statement": ["KONTOAUSZUG"]}
JA_TITLES = {"invoice": ["請求書"], "quotation": ["見積書"], "delivery note": ["納品書"], "statement": ["請求明細書"]}


class Renderer:
    def __init__(self, doc: Doc, rng: random.Random) -> None:
        self.doc, self.rng = doc, rng
        self.pdf = FPDF(format=rng.choice(["A4", "Letter"]))
        self.pdf.set_auto_page_break(True, margin=15)
        need_cjk = doc.meta["lang"] == "ja" or "年" in doc.date_style
        self.fonts = Fonts(self.pdf, need_cjk)
        self.pdf.add_page()
        self.font = self.fonts.mono if doc.layout == "mono" else self.fonts.sans

    # text helpers --------------------------------------------------
    def _font_for(self, text: str) -> str:
        if not text.isascii() and any("\u3000" <= ch <= "\u9fff" for ch in text) and self.fonts.cjk:
            return "j"
        return self.font

    def _safe(self, text: str) -> str:
        if self.fonts.unicode:
            return text
        return text.replace("€", "EUR ").replace("₹", "Rs.").replace("ß", "ss").encode("latin-1", "replace").decode("latin-1")

    def text(self, x: float, y: float, s: str, size: float = 10, bold: bool = False, align: str = "L", w: float = 0) -> None:
        s = self._safe(s)
        font = self._font_for(s)
        self.pdf.set_font(font, "B" if bold and font in ("u", "helvetica") else "", size)
        if align == "R":
            x = x - self.pdf.get_string_width(s)
        self.pdf.text(x, y, s)

    def width(self, s: str, size: float = 10) -> float:
        s = self._safe(s)
        self.pdf.set_font(self._font_for(s), "", size)
        return self.pdf.get_string_width(s)

    def title(self) -> str:
        doc = self.doc
        pool = {"de": DE_TITLES, "ja": JA_TITLES}.get(doc.meta["lang"], TITLES)
        if doc.meta["lang"] != "en" and self.rng.random() < 0.3:
            pool = TITLES
        return self.rng.choice(pool[doc.kind])

    # pieces --------------------------------------------------------
    def vendor_block(self, x: float, y: float) -> float:
        d = self.doc
        self.text(x, y, d.vendor_print, size=self.rng.choice([13, 15, 18]), bold=True)
        y += 6
        self.text(x, y, self.rng.choice(d.vendor.addresses), size=9)
        y += 5
        if d.vendor.country == "UK" and self.rng.random() < 0.6:
            self.text(x, y, f"VAT Reg No. GB {self.rng.randrange(100, 999)} {self.rng.randrange(1000, 9999)} {self.rng.randrange(10, 99)}", size=9)
            y += 5
        if d.vendor.country == "IN" and self.rng.random() < 0.7:
            self.text(x, y, f"GSTIN: 27AAB{self.rng.randrange(1000, 9999)}C1Z{self.rng.randrange(1, 9)}", size=9)
            y += 5
        if d.vendor.country == "DE" and self.rng.random() < 0.5:
            self.text(x, y, f"USt-IdNr.: DE{self.rng.randrange(100000000, 999999999)}", size=9)
            y += 5
        if self.rng.random() < 0.4:
            self.text(x, y, f"Tel +{self.rng.randrange(1, 99)} {self.rng.randrange(1000000, 9999999)}", size=9)
            y += 5
        return y

    def header_pairs(self) -> list[tuple[str, str]]:
        d, rng = self.doc, self.rng
        pairs = []
        if d.kind == "invoice":
            pairs.append((pick(d, rng, "number"), d.number))
        elif d.kind == "quotation":
            pairs.append((rng.choice(["Quotation No:", "Quote #"]), "Q-" + d.number))
        elif d.kind == "delivery note":
            pairs.append(("Delivery Note No:", "DN-" + d.number))
            if rng.random() < 0.5:
                pairs.append((rng.choice(["Invoice No:", "Our invoice"]), d.number))
        else:
            pairs.append(("Account No:", f"AC{rng.randrange(1000, 9999)}"))
        pairs.append((pick(d, rng, "date"), d.date(d.inv_date)))
        if rng.random() < 0.3:
            pairs.insert(rng.randrange(0, len(pairs) + 1), (rng.choice(["PO Number", "Order No.", "Customer PO"]), f"PO-{rng.randrange(1000, 99999)}"))
        if rng.random() < 0.25:
            od = d.inv_date - timedelta(days=rng.randrange(3, 20))
            pairs.append((rng.choice(["Order Date", "Delivery Date", "Ship Date"]), d.date(od)))
            d.meta["distractor_date"] = True
        if d.kind == "quotation":
            pairs.append(("Valid until", d.date(d.inv_date + timedelta(days=30))))
        if d.kind == "invoice" or rng.random() < 0.3:
            if d.due_printed:
                pairs.append((pick(d, rng, "due"), d.date(d.due_printed)))
            if d.terms_text:
                pairs.append((pick(d, rng, "terms"), d.terms_text))
        return pairs

    def items_table(self, x: float, y: float, width: float) -> float:
        d = self.doc
        show_prices = d.kind != "delivery note"
        self.text(x, y, "Description", bold=True)
        self.text(x + width * 0.55, y, "Qty", bold=True, align="R")
        if show_prices:
            self.text(x + width * 0.75, y, self.rng.choice(["Unit Price", "Rate", "Price"]), bold=True, align="R")
            self.text(x + width, y, self.rng.choice(["Amount", "Total", "Line Total"]), bold=True, align="R")
        y += 7
        for desc, qty, price, amount in d.items:
            if y > self.pdf.h - 30:
                self.pdf.add_page()
                y = 25
            self.text(x, y, desc)
            self.text(x + width * 0.55, y, str(qty), align="R")
            if show_prices:
                self.text(x + width * 0.75, y, d.money(price), align="R")
                self.text(x + width, y, d.money(amount), align="R")
            y += 6
        return y + 4

    def totals_rows(self) -> list[tuple[str, str]]:
        d, rng = self.doc, self.rng
        put_cur_everywhere = rng.random() < 0.3
        rows = [(pick(d, rng, "subtotal"), d.money(d.subtotal, put_cur_everywhere))]
        rows += [(lbl, d.money(a, put_cur_everywhere)) for lbl, a in d.tax_lines]
        rows.append((pick(d, rng, "total"), d.money(d.total, True)))
        return rows

    def totals_block(self, x_label: float, x_right: float, y: float) -> float:
        if y > self.pdf.h - 40:
            self.pdf.add_page()
            y = 25
        rows = self.totals_rows()
        for i, (lbl, val) in enumerate(rows):
            last = i == len(rows) - 1
            self.text(x_label, y, lbl, bold=last)
            self.text(x_right, y, val, bold=last, align="R")
            y += 6
        return y

    # layouts -------------------------------------------------------
    def render(self) -> bytes:
        getattr(self, "layout_" + self.doc.layout)()
        return bytes(self.pdf.output())

    def _bill_to(self, x: float, y: float) -> float:
        self.text(x, y, self.rng.choice(["Bill to:", "Sold to", "Customer:", "Invoice to"]), bold=True)
        self.text(x + 28, y, self.rng.choice(BUYER))
        addr = self.rng.choice(BUYER_ADDR)
        if addr:
            y += 5
            self.text(x + 28, y, addr, size=9)
        return y + 8

    def _statement_body(self, y: float) -> None:
        d = self.doc
        self.text(20, y, "Opening balance", bold=True)
        self.text(190, y, d.money(d.subtotal), align="R")
        y += 7
        for i in range(3):
            self.text(20, y, f"Invoice {d.number}-{i}")
            self.text(190, y, d.money(d.items[0][3]), align="R")
            y += 6
        self.text(20, y + 4, "Closing balance", bold=True)
        self.text(190, y + 4, d.money(d.total, True), align="R")

    def _body(self, y: float, width: float = 170) -> float:
        if self.doc.kind == "statement":
            self._statement_body(y)
            return y
        y = self.items_table(20, y, width)
        if self.doc.kind == "delivery note":
            self.text(20, y + 6, "Goods received in good condition: ____________")
            return y
        return self.totals_block(120, 190, y + 2)

    def _maybe_terms_footer(self, y: float) -> None:
        if self.rng.random() < 0.3:
            self.text(20, min(y + 12, self.pdf.h - 20), self.rng.choice(
                ["Thank you for your business.", "Please quote the invoice number with your payment.",
                 "Bank: HSBC  Sort code 40-11-62  Account 41234567"]), size=8)

    def layout_classic(self) -> None:
        y = self.vendor_block(20, 20)
        self.text(105, y + 8, self.title(), size=self.rng.choice([16, 20, 24]), bold=True, align="R" if self.rng.random() < 0.3 else "L")
        y += 20
        for lbl, val in self.header_pairs():
            self.text(20, y, lbl)
            self.text(max(60, 24 + self.width(lbl)), y, val)
            y += 6
        y = self._bill_to(20, y + 4)
        y = self._body(y + 4)
        self._maybe_terms_footer(y)

    def layout_grid(self) -> None:
        self.text(190, 22, self.title(), size=22, bold=True, align="R")
        y = self.vendor_block(20, 20) + 8
        pairs = self.header_pairs()
        colw = 170 / max(len(pairs), 1)
        self.pdf.set_draw_color(150)
        for i, (lbl, val) in enumerate(pairs):
            x = 20 + i * colw
            self.pdf.rect(x, y - 5, colw, 14)
            self.text(x + 2, y, lbl.rstrip(":"), size=8, bold=True)
            self.text(x + 2, y + 6, val, size=9)
        y = self._bill_to(20, y + 18)
        y = self._body(y + 4)
        self._maybe_terms_footer(y)

    def layout_sidebar(self) -> None:
        self.text(20, 20, self.title(), size=20, bold=True)
        y = self.vendor_block(20, 32)
        ry = 32
        for lbl, val in self.header_pairs():
            self.text(150, ry, lbl, align="R")
            self.text(190, ry, val, align="R")
            ry += 6
        y = self._bill_to(20, max(y, ry) + 6)
        y = self._body(y + 4)
        self._maybe_terms_footer(y)

    def layout_oneline(self) -> None:
        d = self.doc
        self.text(20, 20, f"{d.vendor_print}  |  {self.rng.choice(d.vendor.addresses)}", size=10, bold=True)
        y = 34
        if d.kind != "invoice" or self.rng.random() < 0.5:
            self.text(20, 28, self.title(), size=12, bold=True)
            y = 38
        pairs = self.header_pairs()
        for i in range(0, len(pairs), 2):
            lbl, val = pairs[i]
            self.text(20, y, lbl)
            self.text(max(52, 24 + self.width(lbl)), y, val)
            if i + 1 < len(pairs):
                lbl2, val2 = pairs[i + 1]
                self.text(115, y, lbl2)
                self.text(max(148, 119 + self.width(lbl2)), y, val2)
            y += 6
        y = self._bill_to(20, y + 4)
        y = self._body(y + 4)

    def layout_prose(self) -> None:
        d = self.doc
        y = self.vendor_block(20, 20) + 6
        self.text(20, y, self.title(), size=16, bold=True)
        y += 10
        for lbl, val in self.header_pairs():
            self.text(20, y, f"{lbl.rstrip(':')}: {val}")
            y += 6
        y = self._bill_to(20, y + 4)
        if d.kind == "invoice":
            y = self.items_table(20, y + 4, 170)
            for lbl, val in self.totals_rows():
                self.text(20, y, f"{lbl.rstrip(':')}: {val}", bold=False)
                y += 6
        else:
            self._body(y + 4)

    def layout_totals_grid(self) -> None:
        y = self.vendor_block(20, 20)
        self.text(190, 20, self.title(), size=18, bold=True, align="R")
        y += 8
        for lbl, val in self.header_pairs():
            self.text(20, y, lbl)
            self.text(max(65, 24 + self.width(lbl)), y, val)
            y += 6
        y = self._bill_to(20, y + 4)
        if self.doc.kind != "invoice":
            self._body(y + 4)
            return
        y = self.items_table(20, y + 4, 170) + 4
        rows = self.totals_rows()
        colw = 170 / len(rows)
        for i, (lbl, val) in enumerate(rows):
            self.text(20 + (i + 1) * colw - 2, y, lbl, size=8, bold=True, align="R")
            self.text(20 + (i + 1) * colw - 2, y + 6, val, align="R")

    def layout_mono(self) -> None:
        """Plain monospaced text, like the examples in the brief's Appendix N."""
        self.layout_classic()


def render(doc: Doc, rng: random.Random) -> bytes:
    return Renderer(doc, rng).render()


def generate(count: int, seed: int):
    """Yield (file name, pdf bytes, expected, meta)."""
    rng = random.Random(seed)
    fonts = Fonts(FPDF())  # only to learn which fonts this machine has
    for i in range(count):
        doc = make_doc(rng, fonts)
        pdf = render(doc, rng)
        name = f"{seed}_{i:04d}_{doc.vendor.name.split()[0].lower()}.pdf"
        yield name, pdf, doc.expected(), {**doc.meta, "kind": doc.kind, "known": doc.known}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--count", type=int, default=200)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", type=Path, default=Path("data/generated"))
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with open(args.out / "labels.jsonl", "w", encoding="utf-8") as fh:
        for name, pdf, expected, meta in generate(args.count, args.seed):
            (args.out / name).write_bytes(pdf)
            fh.write(json.dumps({"file": name, "expected": expected, "meta": meta}, ensure_ascii=False) + "\n")
    print(f"wrote {args.count} documents to {args.out}")


if __name__ == "__main__":
    main()
