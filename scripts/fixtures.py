"""Fictional fixture specifications and independent ground truth. No extractor imports."""

import json
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1] / "samples"
KEYS = [
    "invoice_number",
    "vendor_id",
    "vendor_name",
    "po_number",
    "currency",
    "gross_total",
]
LAYOUTS = [
    (
        "Invoice number",
        "Vendor ID",
        "Vendor name",
        "PO reference",
        "Currency",
        "Grand total",
    ),
    (
        "Invoice no.",
        "Supplier code",
        "Supplier",
        "Purchase order",
        "Invoice currency",
        "Total incl. tax",
    ),
    ("Invoice #", "Vendor code", "Vendor", "PO number", "Currency", "Gross total"),
    (
        "Invoice number",
        "Supplier ID",
        "Supplier name",
        "PO reference",
        "Currency",
        "Amount due",
    ),
]
CASES = [
    ("INV-1048", 0, False, "52000.00", "mismatch"),
    ("INV-1049", 1, False, "50000.00", "match"),
    ("INV-1050", 2, True, "50000.00", "scan"),
    ("INV-1051", 0, False, None, "missing"),
    ("INV-1052", 1, False, "ambiguous", "ambiguous"),
    ("INV-1053", 2, False, "125000.00", "indian"),
    ("INV-1054", 3, False, "51000.00", "heldout-native"),
    ("INV-1055", 3, True, "49000.00", "heldout-scan"),
]


def make(number, layout, scan, total, tag):
    vals = [
        number,
        "VEND-017",
        "Northstar Office Supplies",
        "PO-2026-0042",
        "INR",
        total,
    ]
    lines = [
        "INVOICE",
        "Issued to Sahyadri Works Pvt Ltd (fictional)",
        "Synthetic demonstration",
    ]
    lines += [f"{label}: {v}" for label, v in zip(LAYOUTS[layout][:-1], vals[:-1])]
    from decimal import Decimal

    amount = Decimal(total if total not in (None, "ambiguous") else "50000.00")
    subtotal = (amount / Decimal("1.18")).quantize(Decimal(".01"))
    lines += [f"Subtotal: {subtotal}", f"Tax: {amount - subtotal}"]
    if total:
        fmt = "1,25,000.00" if tag == "indian" else f"{amount:,.2f}"
        lines.append(f"{LAYOUTS[layout][-1]}: INR {fmt}")
    if tag == "ambiguous":
        lines.append(f"{LAYOUTS[layout][-1]}: INR 52,000.00")
    if layout == 1:  # Supplier block first, summary offset to the right below it.
        lines = lines[:3] + lines[4:6] + [lines[3]] + lines[6:]
    elif layout == 2:  # Remittance summary above the reference block.
        lines = lines[:3] + lines[8:] + lines[3:8]
    elif layout == 3:  # Compact reference-first advice with a footer total.
        lines = lines[:3] + lines[6:8] + lines[3:6] + lines[8:]
    with pymupdf.open() as doc:
        page = doc.new_page(width=520, height=570)
        for i, line in enumerate(lines):
            x = 195 if layout == 1 and i >= 8 else 35
            gap = [36, 32, 40, 28][layout]
            page.insert_text((x, 47 + i * gap), line, fontsize=18 if i == 0 else 14)
        if scan:
            with pymupdf.open() as raster:
                p = raster.new_page(width=520, height=570)
                p.insert_image(
                    p.rect,
                    stream=page.get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png"),
                )
                return raster.tobytes(no_new_id=True, deflate=True)
        return doc.tobytes(no_new_id=True, deflate=True)


def generate():
    ROOT.mkdir(exist_ok=True)
    labels = []
    for number, layout, scan, total, tag in CASES:
        name = f"{number}.pdf"
        (ROOT / name).write_bytes(make(number, layout, scan, total, tag))
        labels.append(
            {
                "file": name,
                "layout": layout + 1,
                "split": "holdout" if layout == 3 else "development",
                "method": "ocr" if scan else "native",
                "fields": {
                    "invoice_number": number,
                    "po_number": "PO-2026-0042",
                    "currency": "INR",
                    "gross_total": total if total is not None else "missing",
                },
            }
        )
    (ROOT / "labels.json").write_text(json.dumps(labels, indent=2))


if __name__ == "__main__":
    generate()
