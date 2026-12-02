from decimal import Decimal

import pytest
from traceap.extract import extract, inspect_pdf, normalize
from traceap.rules import reconcile
from traceap.schema import Lookup, Page, PurchaseOrder

TEXT = """Invoice no.: INV-1048
Vendor ID: VEND-017
Vendor name: Northstar Office Supplies
PO reference: PO-2026-0042
Currency: INR
Subtotal: 45,000.00
Tax: 7,000.00
Grand total: ₹52,000.00"""
PO = PurchaseOrder(
    po_number="PO-2026-0042",
    vendor_id="VEND-017",
    vendor_name="Northstar Office Supplies",
    currency="INR",
    gross_total="50000.00",
)


@pytest.mark.parametrize(
    "before,after,outcome,difference",
    [
        ("52,000.00", "50,000.00", None, "0.00"),
        ("absent", "absent", "AMOUNT_MISMATCH", "2000.00"),
        ("VEND-017", "VEND-999", "VENDOR_MISMATCH", None),
        ("Currency: INR", "Currency: USD", "CURRENCY_MISMATCH", None),
        ("₹52,000.00", "illegible", "MISSING_REQUIRED_FIELD", None),
        ("₹52,000.00", "52000\nGrand total: 51000", "AMBIGUOUS_FIELD", None),
    ],
)
def test_rules(before, after, outcome, difference):
    inv = extract([Page(text=TEXT.replace(before, after), number=2, method="native")])
    report = reconcile(inv, Lookup(outcome="found", po=PO), None, Decimal("0.00"))
    assert [f["code"] for f in report["reasons"]] == ([outcome] if outcome else [])
    assert report["difference"] == difference
    assert inv.gross_total.sources[0].page == 2


def test_format_tolerance_missing_po():
    assert normalize("gross_total", "₹1,25,000.00") == "125000.00"
    assert normalize("gross_total", "1,2,50.00") is None
    inv = extract([Page(number=1, text=TEXT, method="native")])
    assert not reconcile(inv, Lookup(outcome="found", po=PO), None, Decimal("2000.00"))[
        "reasons"
    ]
    assert (
        reconcile(inv, Lookup(outcome="not_found"), None, Decimal(0))["reasons"][0][
            "code"
        ]
        == "PO_NOT_FOUND"
    )


def test_pdf_validation():
    import pymupdf

    with pytest.raises(ValueError):
        inspect_pdf(b"png")
    with pytest.raises(ValueError):
        inspect_pdf(b"%PDF-broken")
    with pymupdf.open() as pdf:
        for _ in range(9):
            pdf.new_page()
        with pytest.raises(ValueError, match="eight"):
            inspect_pdf(pdf.tobytes())
        with pytest.raises(ValueError, match="Encrypted"):
            inspect_pdf(
                pdf.tobytes(
                    encryption=pymupdf.PDF_ENCRYPT_AES_256,
                    owner_pw="owner",
                    user_pw="reader",
                )
            )
