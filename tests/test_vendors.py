import pytest

from app.vendors import find_vendor


def vendor_of(*lines: str) -> str | None:
    m = find_vendor(list(enumerate(lines)))
    return m.vendor.name if m else None


@pytest.mark.parametrize(
    ("printed", "canonical"),
    [
        ("NORTHWIND TRADERS LTD", "Northwind Traders"),
        ("Northwind Traders Limited", "Northwind Traders"),
        ("Nortwind Traders", "Northwind Traders"),  # typo
        ("BLUE HARBOR LOGISTICS LIMITED", "Blue Harbour Logistics"),  # US spelling
        ("Blue Harbour Logistics Ltd | Liverpool", "Blue Harbour Logistics"),
        ("Kestrel Components Inc.  |  880 Industrial Pkwy", "Kestrel Components"),
        ("Kestrell Componets Inc", "Kestrel Components"),  # two typos
        ("Meridian Industrial GmbH · Hafenstraße 22", "Meridian Industrial"),
        ("SAKURA PRECISION K.K.", "Sakura Precision"),
        ("Sakura Precision Co., Ltd.", "Sakura Precision"),
        ("PINECREST PACKAGING PVT. LTD.", "Pinecrest Packaging"),
        ("Pinecrest Packaging Private Limited", "Pinecrest Packaging"),
        ("accounts@blueharbourlogistics.co.uk", "Blue Harbour Logistics"),
    ],
)
def test_known_vendor_variants(printed, canonical):
    assert vendor_of(printed) == canonical


@pytest.mark.parametrize(
    "printed",
    ["Northgate Supplies Ltd", "Blue Ridge Freight Inc", "Sakura Foods KK", "Meridian Consulting LLC",
     "Kessler Werkzeuge GmbH", "Bruviti Services Pvt Ltd", "SHREE GANESH ELECTRICALS"],
)
def test_similar_but_different_companies_are_unknown(printed):
    assert vendor_of(printed) is None


def test_buyer_line_does_not_hide_vendor():
    assert vendor_of("Bill to: Bruviti Services Pvt Ltd", "Pinecrest Packaging Pvt Ltd") == "Pinecrest Packaging"
