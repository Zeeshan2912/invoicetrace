from decimal import Decimal

from .schema import Invoice, Lookup


def reconcile(
    invoice: Invoice, lookup: Lookup, related: str | None, tolerance: Decimal
):
    reasons = []

    def flag(code, field, detail):
        reasons.append({"code": code, "field": field, "detail": detail})

    for field in Invoice.model_fields:
        value = getattr(invoice, field)
        if value.status != "found":
            code = (
                "AMBIGUOUS_FIELD"
                if value.status == "ambiguous"
                else "MISSING_REQUIRED_FIELD"
            )
            flag(code, field, f"{field} is {value.status}")
    po = lookup.po
    diff = None
    if lookup.outcome == "not_found":
        flag("PO_NOT_FOUND", "po_number", "No purchase order with this reference")
    if po:

        def differs(field):
            item = getattr(invoice, field)
            return (
                item.status == "found"
                and item.normalized.casefold() != getattr(po, field).casefold()
            )

        if differs("vendor_id") or differs("vendor_name"):
            flag(
                "VENDOR_MISMATCH",
                "vendor_id",
                "Vendor identity differs from the purchase order",
            )
        if differs("currency"):
            flag(
                "CURRENCY_MISMATCH",
                "currency",
                "Currencies differ. Amount comparison withheld.",
            )
        if differs("po_number"):
            flag(
                "PO_REFERENCE_MISMATCH",
                "po_number",
                "Referenced order differs from retrieved order",
            )
        if not reasons and invoice.po_number.normalized == po.po_number:
            diff = Decimal(invoice.gross_total.normalized) - po.gross_total
            if abs(diff) > tolerance:
                flag(
                    "AMOUNT_MISMATCH",
                    "gross_total",
                    f"Signed variance {po.currency} {diff:+,.2f}",
                )
    if related:
        flag("POSSIBLE_DUPLICATE", "invoice_number", related)
    return {
        "difference": f"{diff:.2f}" if diff is not None else None,
        "tolerance": str(tolerance),
        "reasons": reasons,
        "related_case": related,
    }
