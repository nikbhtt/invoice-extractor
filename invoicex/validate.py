"""Checks that catch the mistakes accounts teams actually find: bad math, wrong tax, duplicates."""
from __future__ import annotations

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from .models import Invoice, Issue

CENT = Decimal("0.01")
TOL = Decimal("0.02")  # allow one-cent rounding on each side
REQUIRED = ("invoice_number", "invoice_date", "total")
RECOMMENDED = ("vendor", "due_date")


def _r(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def validate(inv: Invoice) -> Invoice:
    issues: list[Issue] = []
    add = lambda code, sev, msg: issues.append(Issue(code, sev, msg))

    for f in REQUIRED:
        if getattr(inv, f) in (None, ""):
            add("MISSING_FIELD", "error", f"{f} not found")
    for f in RECOMMENDED:
        if getattr(inv, f) in (None, ""):
            add("MISSING_FIELD", "warning", f"{f} not found")

    for n, li in enumerate(inv.lines, 1):
        expect = _r(li.quantity * li.unit_price)
        if abs(expect - li.amount) > TOL:
            add("LINE_MATH", "error", f"line {n} '{li.description}': {li.quantity} x {li.unit_price} = {expect}, invoice says {li.amount}")

    line_sum = sum((li.amount for li in inv.lines), Decimal(0))
    base = inv.subtotal
    if inv.lines and inv.subtotal is not None and abs(line_sum - inv.subtotal) > TOL:
        add("SUBTOTAL_MISMATCH", "error", f"lines add up to {line_sum}, subtotal says {inv.subtotal}")
    if base is None and inv.lines:
        base = line_sum

    if base is not None:
        for t in inv.taxes:
            if t.rate is not None:
                expect = _r(base * t.rate / 100)
                if abs(expect - t.amount) > TOL:
                    add("TAX_RATE_MISMATCH", "error", f"{t.label} {t.rate}% of {base} is {expect}, invoice says {t.amount}")
        if inv.total is not None:
            expect = base + sum((t.amount for t in inv.taxes), Decimal(0))
            if abs(expect - inv.total) > TOL:
                add("TOTAL_MISMATCH", "error", f"subtotal + tax = {expect}, total says {inv.total}")

    labels = {t.label: t for t in inv.taxes}
    if "IGST" in labels and ({"CGST", "SGST"} & labels.keys()):
        add("GST_SPLIT", "error", "IGST (inter-state) and CGST/SGST (intra-state) on the same invoice")
    if "CGST" in labels and "SGST" in labels and labels["CGST"].rate != labels["SGST"].rate:
        add("GST_SPLIT", "error", f"CGST {labels['CGST'].rate}% and SGST {labels['SGST'].rate}% should be equal halves")

    if inv.invoice_date and inv.due_date and inv.due_date < inv.invoice_date:
        add("DUE_BEFORE_ISSUE", "warning", f"due date {inv.due_date} is before invoice date {inv.invoice_date}")
    if inv.total is not None and inv.total <= 0:
        add("NON_POSITIVE_TOTAL", "warning", f"total is {inv.total} (credit note?)")
    if not inv.lines:
        add("NO_LINE_ITEMS", "warning", "no line items found, so line math was not checked")

    inv.issues = issues
    return inv


def validate_batch(invoices: list[Invoice]) -> list[Invoice]:
    """Validate each invoice, then flag duplicates across the batch (the classic double payment)."""
    for inv in invoices:
        validate(inv)
    by_number = defaultdict(list)
    by_amount = defaultdict(list)
    for inv in invoices:
        vendor = (inv.vendor or "").strip().lower()
        if inv.invoice_number:
            by_number[(vendor, inv.invoice_number.upper())].append(inv)
        if inv.total is not None and inv.invoice_date:
            by_amount[(vendor, inv.total, inv.invoice_date)].append(inv)
    for (_, number), group in by_number.items():
        if len(group) > 1:
            names = ", ".join(i.source for i in group)
            for inv in group:
                inv.issues.append(Issue("DUPLICATE_INVOICE", "error", f"invoice {number} appears {len(group)} times: {names}"))
    for group in by_amount.values():
        numbers = {i.invoice_number for i in group}
        if len(group) > 1 and len(numbers) > 1:
            names = ", ".join(i.source for i in group)
            for inv in group:
                inv.issues.append(Issue("POSSIBLE_DUPLICATE", "warning", f"same vendor, date and total as: {names}"))
    return invoices
