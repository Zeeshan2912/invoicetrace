import os
import re
from decimal import Decimal

import pymupdf
import pytesseract
from PIL import Image

from .schema import Invoice, Page, Source, Value

LIMIT = 5 * 1024 * 1024
LABELS = {
    "invoice_number": r"Invoice (?:number|no\.?|#)",
    "vendor_id": r"(?:Vendor|Supplier) (?:ID|code)",
    "vendor_name": r"(?:Vendor|Supplier)(?: name)?",
    "po_number": r"(?:PO (?:number|no\.?|reference)|Purchase order)",
    "currency": r"(?:Invoice )?Currency",
    "gross_total": r"(?:Grand total|Gross total|Total incl\. tax|Total payable)",
}


def inspect_pdf(data):
    if not data.startswith(b"%PDF-"):
        raise ValueError("Upload a PDF file.")
    if len(data) > LIMIT:
        raise ValueError("The PDF exceeds 5 MiB.")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            if pdf.needs_pass:
                raise ValueError("Encrypted PDFs are unsupported.")
            if not 1 <= len(pdf) <= 8:
                raise ValueError("Upload between one and eight pages.")
            if pdf.is_repaired:
                raise ValueError("The PDF is damaged.")
            if any(max(p.rect.width, p.rect.height) > 1600 for p in pdf):
                raise ValueError("Page dimensions exceed the rendering limit.")
    except (RuntimeError, pymupdf.FileDataError) as exc:
        raise ValueError("Unable to read this PDF.") from exc


def pages(data):
    result = []
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        for p in pdf:
            text = p.get_text(sort=True)
            method = "native"
            if len(re.findall(r"[A-Za-z0-9]", text)) < 10:
                method = "ocr"
                pix = p.get_pixmap(
                    matrix=pymupdf.Matrix(2, 2), colorspace=pymupdf.csRGB, alpha=False
                )
                image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                if os.getenv("TESSERACT_CMD"):
                    pytesseract.pytesseract.tesseract_cmd = os.environ["TESSERACT_CMD"]
                text = pytesseract.image_to_string(
                    image, lang="eng", config="--psm 6", timeout=30
                )
            result.append(Page(number=p.number + 1, text=text[:40000], method=method))
    return result


def normalize(field, raw):
    value = " ".join(raw.split())
    if field == "gross_total":
        value = re.sub(r"^(?:₹|Rs\.?|INR|USD)\s*", "", value, flags=re.I)
        if not re.fullmatch(
            r"(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d{1,2})?", value
        ):
            return None
        amount = Decimal(value.replace(",", ""))
        return f"{amount:.2f}" if amount < Decimal("1e14") else None
    if field == "currency":
        return value.upper() if re.fullmatch(r"[A-Za-z]{3}", value) else None
    if field in ("invoice_number", "vendor_id", "po_number"):
        return (
            value.upper()
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9/-]{1,63}", value)
            else None
        )
    return value if 1 < len(value) <= 120 else None


def resolve(field, sources):
    normalized = {normalize(field, s.raw) for s in sources}
    if len(normalized) == 1 and None not in normalized:
        return Value(status="found", normalized=normalized.pop(), sources=sources)
    return Value(
        status="ambiguous" if len(normalized) > 1 else "missing", sources=sources
    )


def extract(pages_):
    result = {}
    for field, label in LABELS.items():
        pattern = re.compile(rf"^\s*(?:{label})\s*(?::|\||=)\s*(.*?)\s*$", re.I)
        sources = []
        for page in pages_:
            for line in page.text.splitlines():
                match = pattern.fullmatch(line)
                if match and len(line) <= 240:
                    sources.append(
                        Source(
                            page=page.number,
                            method=page.method,
                            snippet=line.strip(),
                            raw=match[1],
                        )
                    )
        result[field] = resolve(field, sources)
    return Invoice(**result)
