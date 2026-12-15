"""Rules that read invoice text into an Invoice. No model needed for the common layouts."""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Optional

from .models import Invoice, LineItem, TaxLine
from .numbers import detect_currency, find_amounts, parse_amount, parse_date

NUMBER_RE = re.compile(
    r"\b(?:invoice|inv|bill)\s*(?:no\.?|number|num|#)\s*[:#.]?\s*([A-Z0-9][A-Z0-9/_.-]{1,30})", re.I
)
INVOICE_DATE_RE = re.compile(r"\b(?:invoice date|date of issue|issue date|invoice dt\.?|dated)\s*[:.-]?\s*(.+)", re.I)
PLAIN_DATE_RE = re.compile(r"^\s*date\s*[:.-]\s*(.+)", re.I)
DUE_RE = re.compile(r"\b(?:due date|payment due|due on|due by)\s*[:.-]?\s*(.+)", re.I)
FROM_RE = re.compile(r"^\s*(?:from|vendor|supplier|seller|sold by)\s*[:.-]\s*(.+)", re.I)
BILL_TO_RE = re.compile(r"^\s*(?:bill(?:ed)? to|invoice to|customer|buyer)\s*[:.-]?\s*(.*)", re.I)
HEADER_RE = re.compile(r"\b(description|item|particulars)\b.*\b(qty|quantity|units?)\b", re.I)
SUBTOTAL_RE = re.compile(r"^\s*(sub[\s-]?total|taxable (?:value|amount)|net amount)\b", re.I)
TAX_RE = re.compile(r"^\s*(cgst|sgst|utgst|igst|gst|vat|sales tax|tax)\b", re.I)
TOTAL_RE = re.compile(r"^\s*(grand total|total amount(?: due)?|total due|amount due|balance due|invoice total|total)\b", re.I)
PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
LINE_RE = re.compile(r"^(?P<desc>.*?[A-Za-z].*?)\s+(?P<qty>\d+(?:\.\d+)?)\s+(?P<price>\S+)\s+(?P<amt>\S+)\s*$")
TITLE_WORDS = {"invoice", "tax invoice", "proforma invoice", "commercial invoice", "bill", "receipt"}


def _last_amount(line: str, decimal_comma: bool) -> Optional[Decimal]:
    cleaned = PERCENT_RE.sub(" ", line)
    found = find_amounts(cleaned)
    return parse_amount(found[-1], decimal_comma) if found else None


def parse_text(text: str, source: str = "", us_dates: bool = False, decimal_comma: bool = False) -> Invoice:
    inv = Invoice(source=source)
    lines = [ln.rstrip() for ln in text.splitlines()]
    nonblank = [ln for ln in lines if ln.strip()]
    inv.currency = detect_currency(text)

    def setf(name, value):
        if value is not None and getattr(inv, name) in (None, ""):
            setattr(inv, name, value)
            inv.field_sources[name] = "text"

    in_items = False
    total_rank = None  # lower is better: "grand total"/"amount due" beat a bare "total"
    for i, raw in enumerate(lines):
        line = raw.strip()
        if not line:
            continue
        if m := NUMBER_RE.search(line):
            setf("invoice_number", m.group(1).rstrip(".,"))
        if m := DUE_RE.search(line):
            setf("due_date", parse_date(m.group(1), us_dates))
        if m := INVOICE_DATE_RE.search(line):
            setf("invoice_date", parse_date(m.group(1), us_dates))
        elif m := PLAIN_DATE_RE.search(line):
            setf("invoice_date", parse_date(m.group(1), us_dates))
        if m := FROM_RE.match(line):
            setf("vendor", m.group(1).strip())
        if m := BILL_TO_RE.match(line):
            rest = m.group(1).strip()
            if not rest:
                rest = next((ln.strip() for ln in lines[i + 1:] if ln.strip()), "")
            setf("bill_to", rest or None)

        if HEADER_RE.search(line):
            in_items = True
            continue
        if SUBTOTAL_RE.match(line):
            in_items = False
            setf("subtotal", _last_amount(line, decimal_comma))
            continue
        if TAX_RE.match(line) and not TOTAL_RE.match(line):
            in_items = False
            amt = _last_amount(line, decimal_comma)
            if amt is not None:
                rate = PERCENT_RE.search(line)
                label = TAX_RE.match(line).group(1).upper()
                inv.taxes.append(TaxLine(label, Decimal(rate.group(1)) if rate else None, amt))
            continue
        if m := TOTAL_RE.match(line):
            in_items = False
            rank = 1 if m.group(1).lower() == "total" else 0
            amt = _last_amount(line, decimal_comma)
            if amt is not None and (total_rank is None or rank < total_rank):
                inv.total, total_rank = amt, rank
                inv.field_sources["total"] = "text"
            continue
        if in_items:
            if m := LINE_RE.match(line):
                qty = parse_amount(m.group("qty"), decimal_comma)
                price = parse_amount(m.group("price"), decimal_comma)
                amt = parse_amount(m.group("amt"), decimal_comma)
                if None not in (qty, price, amt):
                    inv.lines.append(LineItem(m.group("desc").strip(), qty, price, amt))

    if inv.vendor is None and nonblank:
        # Most invoices print the seller's name at the top, above or below the word "Invoice".
        for ln in nonblank[:4]:
            s = ln.strip()
            if s.lower() in TITLE_WORDS or NUMBER_RE.search(s) or PLAIN_DATE_RE.match(s) or INVOICE_DATE_RE.search(s):
                continue
            inv.vendor = s
            inv.field_sources["vendor"] = "text"
            break
    return inv
