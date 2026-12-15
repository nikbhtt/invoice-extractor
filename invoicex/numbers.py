"""Parse money amounts and dates the way they appear on real invoices."""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

CURRENCY_SYMBOLS = {"₹": "INR", "$": "USD", "€": "EUR", "£": "GBP"}
CURRENCY_CODES = ("INR", "USD", "EUR", "GBP", "AUD", "CAD", "SGD", "AED")

# 1,234.56  1,23,456.78  1234  (1,234.56)  -12.50  1.234,56 (European, only when asked)
AMOUNT_RE = re.compile(r"\(?-?\d{1,3}(?:[,.\s]\d{2,3})*(?:[.,]\d{1,2})?\)?|\(?-?\d+(?:[.,]\d{1,2})?\)?")


def parse_amount(text: str, decimal_comma: bool = False) -> Optional[Decimal]:
    """Parse one money amount. Returns None if the text holds no number."""
    if text is None:
        return None
    s = text.strip()
    for sym in CURRENCY_SYMBOLS:
        s = s.replace(sym, "")
    for code in CURRENCY_CODES:
        s = re.sub(rf"\b{code}\b", "", s, flags=re.I)
    s = s.replace("Rs.", "").replace("Rs", "").strip()
    negative = s.startswith("(") and s.endswith(")") or s.startswith("-")
    s = s.strip("()- ")
    if not s:
        return None
    if decimal_comma:
        s = s.replace(".", "").replace(" ", "").replace(",", ".")
    else:
        s = s.replace(",", "").replace(" ", "")
    try:
        value = Decimal(s)
    except InvalidOperation:
        return None
    return -value if negative else value


def find_amounts(line: str) -> list[str]:
    """Raw amount-looking tokens in a line, left to right."""
    return [m.group(0) for m in AMOUNT_RE.finditer(line) if re.search(r"\d", m.group(0))]


def detect_currency(text: str) -> Optional[str]:
    for code in CURRENCY_CODES:
        if re.search(rf"\b{code}\b", text):
            return code
    for sym, code in CURRENCY_SYMBOLS.items():
        if sym in text:
            return code
    if re.search(r"\bRs\.?\s?\d", text):
        return "INR"
    return None


DATE_FORMATS = (
    "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y",
    "%b %d, %Y", "%B %d, %Y", "%d-%b-%Y", "%m/%d/%Y",
)
DATE_RE = re.compile(
    r"\d{4}-\d{2}-\d{2}|\d{1,2}[/.-]\d{1,2}[/.-]\d{4}|\d{1,2}[ -][A-Za-z]{3,9}[ -]\d{4}|[A-Za-z]{3,9} \d{1,2}, \d{4}"
)


def parse_date(text: str, us_dates: bool = False) -> Optional[date]:
    """Parse the first date in text. Day-first unless us_dates=True."""
    m = DATE_RE.search(text or "")
    if not m:
        return None
    raw = m.group(0)
    formats = DATE_FORMATS
    if us_dates:
        formats = ("%m/%d/%Y",) + tuple(f for f in DATE_FORMATS if f != "%m/%d/%Y")
    for fmt in formats:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None
