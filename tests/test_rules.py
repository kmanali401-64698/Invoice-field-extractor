"""The business rules in Appendix O and the brief's date rule, on small text invoices."""

from pathlib import Path

import pytest

from app.extract import extract
from app.layout import from_text


def run(text: str) -> dict:
    return extract(from_text(text))


def test_o1_terms_give_due_date():
    r = run("""
Northwind Traders Ltd
INVOICE
Invoice No:   NW-2001
Invoice Date: 14/09/2026
Terms:        Net 30
Subtotal      100.00
VAT 20%        20.00
Total     GBP 120.00
""")
    assert r["due_date"] == "2026-10-14"
    assert any("Net 30" in w for w in r["warnings"])


def test_o1_printed_due_date_wins_over_terms_with_warning():
    r = run("""
Northwind Traders Ltd
Invoice No:   NW-2002
Invoice Date: 14/09/2026
Due Date:     20/10/2026
Terms:        Net 30
Total     GBP 120.00
""")
    assert r["due_date"] == "2026-10-20"
    assert any("differs from terms" in w for w in r["warnings"])


def test_o1_days_wording():
    r = run("""
Blue Harbour Logistics Ltd
Invoice No:   BH-1
Invoice Date: 1 September 2026
Payment terms: 14 days
Total     GBP 10.00
""")
    assert r["due_date"] == "2026-09-15"


def test_o2_arithmetic_mismatch_returns_printed_values():
    r = run("""
Northwind Traders Ltd
Invoice No:   NW-3
Invoice Date: 14/09/2026
Subtotal      500.00
VAT 20%       100.00
Total     GBP 610.00
""")
    assert (r["subtotal"], r["tax"], r["total"]) == (500.0, 100.0, 610.0)
    assert any("not the printed total" in w for w in r["warnings"])
    assert r["confidence"]["total"] < 0.8


def test_o3_no_currency_printed_uses_vendor_currency():
    r = run("""
Sakura Precision KK
Invoice No.: 88213
Issue date: 2026/09/03
Subtotal    60,000
Tax (10%)    6,000
Total       66,000
""")
    assert r["currency"] == "JPY"
    assert r["confidence"]["currency"] < 0.9
    assert any("No currency printed" in w for w in r["warnings"])


def test_o4_quotation_returns_nulls_with_vendor():
    r = run("""
Meridian Industrial GmbH
QUOTATION
Quotation No.  Q-118
Date           01.09.2026
Total          1.219,16 EUR
""")
    assert r["vendor"] == "Meridian Industrial"
    assert all(r[f] is None for f in ("invoice_number", "invoice_date", "due_date", "currency", "subtotal", "tax", "total"))
    assert any("quotation" in w for w in r["warnings"])


def test_o4_delivery_note_with_invoice_reference_is_still_a_delivery_note():
    r = run("""
Northwind Traders Ltd
DELIVERY NOTE
Delivery Note No:  DN-7731
Invoice No:        NW-1042
Date:              04/09/2026
""")
    assert r["invoice_number"] is None
    assert any("delivery note" in w for w in r["warnings"])


def test_o5_jpy_amounts_have_two_decimals_as_numbers():
    r = run("""
Sakura Precision KK
Invoice No.: SP-1
Issue date: 2026.09.03
Subtotal    ¥197,000
Consumption tax 10%    ¥19,700
Total       ¥216,700
""")
    assert r["total"] == 216700.0 and isinstance(r["total"], float)
    assert r["currency"] == "JPY"


def test_ambiguous_date_uses_vendor_country_and_warns():
    us = run("""
Kestrel Components Inc
Invoice #: KC-1
Date: 9/3/26
Total $ 10.00
""")
    uk = run("""
Northwind Traders
Invoice #: NW-1
Date: 9/3/26
Total £ 10.00
""")
    assert us["invoice_date"] == "2026-09-03"
    assert uk["invoice_date"] == "2026-03-09"
    assert any("month-first" in w for w in us["warnings"])
    assert any("day-first" in w for w in uk["warnings"])


def test_unambiguous_date_on_same_invoice_settles_the_order():
    # A US vendor, but 25/09/2026 can only be day-first, so 03/10/2026 is 3 October.
    r = run("""
Kestrel Components Inc
Invoice #: KC-2
Invoice Date: 25/09/2026
Due Date: 03/10/2026
Total $ 10.00
""")
    assert r["due_date"] == "2026-10-03"


def test_split_gst_is_summed():
    r = run("""
Pinecrest Packaging Pvt Ltd
Invoice No: PP-1
Invoice Date: 03/09/2026
Taxable Value   12,000.00
CGST @ 9%        1,080.00
SGST @ 9%        1,080.00
Grand Total  ₹  14,160.00
""")
    assert r["tax"] == 2160.0
    assert r["total"] == 14160.0


def test_item_column_headed_total_is_not_the_invoice_total():
    r = run("""
Kestrel Components Inc
Invoice #: KC-3
Date: 09/15/2026
Description            Qty      Total
Bearing kit             10     145.00
Subtotal                       145.00
Sales tax                       10.51
Amount owing                 $ 155.51
""")
    assert r["total"] == 155.51


def test_vat_registration_number_is_not_tax():
    r = run("""
Northwind Traders Ltd
VAT No. GB 123 4567 89
Invoice No: NW-5
Invoice Date: 03/09/2026
Subtotal      100.00
VAT 20%        20.00
Total     GBP 120.00
""")
    assert r["tax"] == 20.0


def test_unknown_vendor():
    r = run("""
Acme Widgets Ltd
Invoice No: 7781
Invoice Date: 21/08/2026
Total INR 14,160.00
""")
    assert r["vendor"] == "unknown"
    assert r["confidence"]["vendor"] <= 0.3
    assert "Vendor name not in the canonical list." in r["warnings"]


def test_empty_document():
    r = extract(from_text(""))
    assert r["vendor"] == "unknown" and r["total"] is None


def test_response_shape():
    r = run("Northwind Traders\nInvoice No: NW-1\nTotal GBP 1.00")
    assert list(r) == ["vendor", "invoice_number", "invoice_date", "due_date", "currency",
                       "subtotal", "tax", "total", "confidence", "warnings"]
    assert set(r["confidence"]) == set(list(r)[:8])
    assert all(0 <= v <= 1 for v in r["confidence"].values())


def test_german_vat_id_is_not_a_tax_amount():
    r = run("""
Meridian Industrial GmbH
USt-IdNr.: DE636141527
Rechnungsnummer   RE-2026-6112
Datum             27.09.2026
Zwischensumme     EUR 29.601,28
USt. 19%          EUR 5.624,24
Gesamtbetrag      EUR 35.235,52
""")
    assert r["tax"] == 5624.24


def test_buyer_address_does_not_decide_currency():
    # Unknown Japanese vendor, no currency printed; the buyer is in India.
    r = run("""
Sakura Foods KK
Osaka 530-0001, Japan
Bill No: SF1775
Invoice to   Bruviti Services Private Limited
Kharadi, Pune 411014, India
Goods total:  2,243,694
Tax (10%):      224,369
Balance Due:  2,468,063
""")
    assert r["currency"] == "JPY"


def test_terms_value_under_a_header_cell():
    r = run("""
Meridian Industrial
Invoice #       Date          Terms
RE-2026-9889    2026-08-15    15 days
Sub-Total       EUR 1.876,98
""")
    assert r["due_date"] == "2026-08-30"


def test_statement_title_sharing_a_cell_with_the_vendor_name():
    doc = from_text("""
Account No   AC7664
Opening balance   1,110.26
Invoice NW-3158-0   128.32
Closing balance   GBP 1,332.31
""")
    # Rendered PDFs put the vendor name and a large title in one cell.
    from app.layout import Cell, Line

    doc.lines.insert(0, Line([Cell("NORTHWIND TRADERS LIMITED STATEMENT OF ACCOUNT", 0, 400, 22.0)], 0, 0))
    for i, line in enumerate(doc.lines):
        line.index = i
    r = extract(doc)
    assert r["vendor"] == "Northwind Traders"
    assert r["total"] is None and r["invoice_number"] is None
    assert any("statement" in w for w in r["warnings"])


def test_bank_account_number_in_footer_is_not_an_amount():
    r = run("""
Sakura Precision KK
Invoice #: SP-1
Date: 2026.09.03
Item          10      2,074,170
Value of goods        2,074,170
JCT 10%                 207,418
Amount owing      JPY 2,281,588
Bank: MUFG  Account   41234567
""")
    assert (r["subtotal"], r["tax"], r["total"]) == (2074170.0, 207418.0, 2281588.0)


# --- added during the audit -------------------------------------------------


def test_customer_is_not_taken_as_the_supplier():
    r = run("""
Acme Office Supplies Ltd
12 High St, Leeds, UK
INVOICE
Invoice No: AC-5
Invoice Date: 14/10/2026
Bill to:   Kestrel Components Inc
           880 Industrial Pkwy, Dayton OH
Total GBP 10.00
""")
    assert r["vendor"] == "unknown"


def test_supplier_beside_a_bill_to_block_naming_another_vendor():
    r = run("""
Northwind Traders Ltd          Bill to:  Blue Harbour Logistics Ltd
Bristol, UK                    Liverpool, UK
Invoice No: NW-9
Invoice Date: 14/10/2026
Total GBP 10.00
""")
    assert r["vendor"] == "Northwind Traders"


def test_impossible_date_is_rejected_not_corrected():
    r = run("""
Northwind Traders
Invoice No: NW-1
Invoice Date: 31/02/2026
Terms: Net 30
Total GBP 10.00
""")
    assert r["invoice_date"] is None
    assert r["due_date"] is None  # no invoice date, so terms cannot give a due date
    assert r["confidence"]["invoice_date"] == 0 and r["confidence"]["due_date"] == 0
    assert any("31/02/2026" in w and "not a valid" in w for w in r["warnings"])


def test_terms_without_an_invoice_date_do_not_invent_a_due_date():
    r = run("""
Northwind Traders
Invoice No: NW-2
Terms: Net 30
Total GBP 10.00
""")
    assert r["invoice_date"] is None and r["due_date"] is None
    assert any("Net 30" in w and "no due date was calculated" in w for w in r["warnings"])


def test_numbers_from_dates_and_ids_are_never_used_as_amounts():
    # No item table and no subtotal or tax lines: those fields must stay empty.
    r = run("""
Acme Office Supplies Ltd
Invoice No: AC-5
Invoice Date: 14/10/2026
Total GBP 10.00
""")
    assert (r["subtotal"], r["tax"], r["total"]) == (None, None, 10.0)
    assert r["confidence"]["subtotal"] == 0 and r["confidence"]["tax"] == 0


@pytest.mark.parametrize(
    "label",
    ["Invoice No:", "Invoice Number", "Invoice #", "Inv. No.", "Reference #", "Bill No:", "Document No.",
     "Rechnungsnummer", "請求書番号"],
)
def test_invoice_number_labels(label):
    r = run(f"Northwind Traders\n{label}   NW-4471\nInvoice Date: 14/10/2026\nTotal GBP 10.00")
    assert r["invoice_number"] == "NW-4471"


@pytest.mark.parametrize(
    ("vendor_line", "total_line", "currency"),
    [("Northwind Traders", "Total £ 10.00", "GBP"), ("Kestrel Components", "Total $ 10.00", "USD"),
     ("Meridian Industrial GmbH", "Gesamtbetrag 10,00 €", "EUR"), ("Sakura Precision KK", "Total ¥1,000", "JPY"),
     ("Pinecrest Packaging", "Grand Total ₹ 10.00", "INR")],
)
def test_each_vendor_and_currency(vendor_line, total_line, currency):
    r = run(f"{vendor_line}\nInvoice No: X-1\nInvoice Date: 2026-10-14\n{total_line}")
    assert r["currency"] == currency
    assert r["confidence"]["currency"] >= 0.9  # printed, not inferred


def test_unknown_vendor_with_no_currency_evidence_stays_null():
    r = run("Acme Widgets\nInvoice No: 1\nInvoice Date: 2026-10-14\nTotal 10.00")
    assert r["currency"] is None
    assert r["confidence"]["currency"] == 0


def test_warnings_are_not_repeated():
    r = run("Acme Widgets\nInvoice No: 1\nTotal 10.00\nTotal 10.00")
    assert len(r["warnings"]) == len(set(r["warnings"]))


def test_amount_rounding_to_two_decimals():
    r = run("Northwind Traders\nInvoice No: NW-1\nSubtotal 1,000.5\nVAT 200.1\nTotal GBP 1,200.60")
    assert (r["subtotal"], r["tax"], r["total"]) == (1000.5, 200.1, 1200.6)


# --- P19: payment instructions are not amounts --------------------------------


def test_p19_exact_reported_case():
    r = run("""
Northwind Traders
Invoice No: NW-1
Invoice Date: 14/10/2026
Please pay within 30 days of the invoice date.
Subtotal GBP 1.00
Tax GBP 0.00
Total GBP 1.00
""")
    assert (r["subtotal"], r["tax"], r["total"]) == (1.0, 0.0, 1.0)
    assert not any("not the printed total" in w for w in r["warnings"])


@pytest.mark.parametrize(
    "instruction",
    [
        "Please pay within 30 days of the invoice date.",  # failed before the fix: total 30.0
        "Please pay within 30 days.",
        "Please pay before 15 days.",
        "Please pay by 30/11/2026.",  # failed before the fix: total 2026.0
    ],
)
def test_p19_payment_instruction_without_subtotal_or_tax(instruction):
    # No subtotal/tax lines, so the arithmetic cross-check cannot rescue a wrong pick.
    r = run(f"Northwind Traders\nInvoice No: NW-1\nInvoice Date: 14/10/2026\n{instruction}\nTotal GBP 1.00")
    assert r["total"] == 1.0


def test_p19_please_pay_with_an_amount_is_still_the_total():
    r = run("""
Northwind Traders
Invoice No: NW-4
Invoice Date: 14/10/2026
Subtotal      100.00
VAT            20.00
Please pay    GBP 120.00
""")
    assert (r["subtotal"], r["tax"], r["total"]) == (100.0, 20.0, 120.0)


@pytest.mark.parametrize("label", ["Amount Due", "Balance Due", "Total Payable", "Total"])
def test_p19_ordinary_total_labels_unchanged(label):
    r = run(f"Northwind Traders\nInvoice No: NW-5\nInvoice Date: 14/10/2026\nPlease pay within 30 days.\n"
            f"Subtotal 100.00\nVAT 20.00\n{label}   GBP 120.00")
    assert r["total"] == 120.0
    assert r["due_date"] == "2026-11-13"  # the same sentence still gives the terms


# --- terms written as a bare number, and warning text --------------------------


def test_bare_number_after_a_terms_label_is_days_with_a_warning():
    r = run("Northwind Traders\nInvoice No: NW-6\nInvoice Date: 14/10/2026\nPayment terms: 30\nTotal GBP 1.00")
    assert r["due_date"] == "2026-11-13"
    assert any("no unit printed" in w for w in r["warnings"])


def test_bare_number_without_a_terms_label_is_ignored():
    r = run("Northwind Traders\nInvoice No: NW-7\nInvoice Date: 14/10/2026\nReference: 30\nTotal GBP 1.00")
    assert r["due_date"] is None


def test_implausible_bare_terms_number_is_ignored():
    r = run("Northwind Traders\nInvoice No: NW-8\nInvoice Date: 14/10/2026\nPayment terms: 2026\nTotal GBP 1.00")
    assert r["due_date"] is None


def test_terms_warning_has_no_dot_leaders():
    r = run("Blue Harbour Logistics\nInvoice No: BH-1\nIssued .............. 21st August 2026\n"
            "Payment ............. 14 days from date of invoice\nTotal GBP 1.00")
    assert r["due_date"] == "2026-09-04"
    assert not any(".." in w for w in r["warnings"])


# --- unknown amount labels on invoices whose totals do not add up --------------
# (the four misses in the generated set, seed 505: an O2 arithmetic fault plus a
#  label outside the vocabulary, e.g. "Net payable", "Value of goods")


def test_unknown_total_label_below_tax_is_returned_as_printed_with_warnings():
    r = run("""
Kestrel Components Inc
Invoice #: KC-1
Date: 10/14/2026
Goods total      $23,198.60
Tax               $2,058.88
Net payable      $25,256.98
""")
    assert (r["subtotal"], r["tax"], r["total"]) == (23198.6, 2058.88, 25256.98)
    assert any("not the printed total" in w for w in r["warnings"])
    assert any("total label was not recognised" in w for w in r["warnings"])
    assert r["confidence"]["total"] < 0.3


def test_unknown_subtotal_label_above_tax_is_returned_as_printed():
    r = run("""
Sakura Precision KK
Invoice No.: SP-1
Invoice date: 2026/09/03
Value of goods       1,956,502
Tax (10%)              195,650
Amount Payable   JPY 2,152,162
""")
    assert (r["subtotal"], r["tax"], r["total"]) == (1956502.0, 195650.0, 2152162.0)
    assert any("subtotal label was not recognised" in w for w in r["warnings"])


def test_totals_grid_with_unknown_label_and_faulty_arithmetic():
    r = run("""
Acme Office Supplies Pvt Ltd
Invoice No: AC-9
Invoice Date: 03/09/2026
Description      Qty      Rate     Line Total
Paper A4          10    1261.41      12614.12
Net Total      CGST @ 9%      SGST @ 9%      Net payable
12614.12       1135.27        1135.27        INR 14885.66
""")
    assert (r["subtotal"], r["tax"], r["total"]) == (12614.12, 2270.54, 14885.66)
    assert any("not the printed total" in w for w in r["warnings"])


def test_unlabelled_amount_not_directly_after_tax_is_not_taken():
    # "Amount paid" is not next to the tax line, and the totals do not add up.
    r = run("""
Kestrel Components Inc
Invoice #: KC-2
Date: 10/14/2026
Goods total      $100.00
Tax                $7.25
Thank you for your business
Amount paid       $50.00
""")
    assert r["total"] is None


def test_unlabelled_amount_needs_the_other_two_labelled():
    # Only the tax is labelled: two unknown amounts that do not add up stay empty.
    r = run("""
Kestrel Components Inc
Invoice #: KC-3
Date: 10/14/2026
Value of goods    $100.00
Tax                 $7.25
Net payable       $110.00
""")
    assert r["subtotal"] is None and r["total"] is None
    assert r["tax"] == 7.25


def test_zero_tax_invoice_with_unknown_labels_keeps_subtotal_and_total():
    # Seed 606 miss: subtotal and total are the same value on different lines.
    r = run("""
Kestrel Components Inc
Invoice #: KC-4
Date: 10/14/2026
Description          Qty     Rate    Line Total
Handling charges       6   438.09       2628.54
Shipping              42   436.27      18323.34
Bubble wrap roll      14   446.08       6245.12
Value of goods            27197.00
Tax (0%)                      0.00
Amount owing          USD 27197.00
""")
    assert (r["subtotal"], r["tax"], r["total"]) == (27197.0, 0.0, 27197.0)
    assert not any("not the printed total" in w for w in r["warnings"])


# --- one PDF holding two invoices (Appendix N prints Northwind then Kestrel) --

_HW = Path(__file__).parent.parent / "data" / "handwritten"
TWO_INVOICES = (_HW / "northwind_1042.txt").read_text("utf-8") + "\n\n" + (_HW / "kestrel_0311.txt").read_text("utf-8")
SEVERAL = "names more than one known supplier"


def test_two_invoices_in_one_document_are_flagged_not_presented_as_one():
    # The reported failure: vendor and number came from Northwind, the totals
    # and currency from Kestrel, with full confidence and no hint of the mix.
    r = run(TWO_INVOICES)
    warning = next(w for w in r["warnings"] if SEVERAL in w)
    assert "Northwind Traders" in warning and "Kestrel Components" in warning
    assert all(c <= 0.5 for c in r["confidence"].values())


@pytest.mark.parametrize(
    ("name", "vendor", "number", "currency", "total"),
    [("kestrel_0311", "Kestrel Components", "KC-0311", "USD", 242.17),
     ("northwind_1042", "Northwind Traders", "NW-1042", "GBP", 433.92)],
)
def test_each_appendix_n_invoice_on_its_own_is_correct_and_not_flagged(name, vendor, number, currency, total):
    r = run((_HW / f"{name}.txt").read_text("utf-8"))
    assert (r["vendor"], r["invoice_number"], r["currency"], r["total"]) == (vendor, number, currency, total)
    assert not any(SEVERAL in w for w in r["warnings"])
    assert not any("differs from the vendor's usual" in w for w in r["warnings"])


def test_known_vendor_as_the_customer_is_not_a_second_supplier():
    r = run("""
Northwind Traders Ltd
Invoice No: NW-77
Invoice Date: 14/10/2026
Bill to:   Kestrel Components Inc
           Dayton OH
Total GBP 10.00
""")
    assert r["vendor"] == "Northwind Traders"
    assert not any(SEVERAL in w for w in r["warnings"])


def test_look_alike_company_name_is_not_a_second_supplier():
    r = run("Northwind Traders Ltd\nInvoice No: NW-78\nInvoice Date: 14/10/2026\n"
            "Delivered by Northgate Supplies Ltd\nTotal GBP 10.00")
    assert not any(SEVERAL in w for w in r["warnings"])
