"""Synthetic invoice PDFs for tests and demos. Every company here is made up.

Needs reportlab (pip install "invoicex[samples]").
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

D = Decimal
CENT = D("0.01")


def _d(v) -> Decimal:
    return D(str(v).replace(",", ""))


def _money(x: Decimal, sym: str) -> str:
    return f"{sym}{x.quantize(CENT, rounding=ROUND_HALF_UP):,}"


def invoice_lines(spec: dict) -> list[str]:
    """Render a spec to the text lines that will be drawn on the PDF."""
    sym = spec.get("symbol", "")
    out = [spec["vendor"], spec.get("title", "TAX INVOICE"), ""]
    out.append(f"{spec.get('number_label', 'Invoice No')}: {spec['number']}")
    out.append(f"{spec.get('date_label', 'Invoice Date')}: {spec['date']}")
    if spec.get("due"):
        out.append(f"Due Date: {spec['due']}")
    out += ["", "Bill To:", spec.get("bill_to", "Northwind Retail Pvt Ltd"), ""]
    out.append("Description    Qty    Unit Price    Amount")
    sub = D(0)
    for desc, qty, price, *amt in spec["lines"]:
        qty, price = _d(qty), _d(price)
        amount = _d(amt[0]) if amt else (qty * price).quantize(CENT)
        sub += amount
        out.append(f"{desc}    {qty}    {_money(price, sym)}    {_money(amount, sym)}")
    out.append("")
    sub = _d(spec["subtotal"]) if "subtotal" in spec else sub
    out.append(f"Subtotal    {_money(sub, sym)}")
    tax_total = D(0)
    for label, rate, *amt in spec.get("taxes", []):
        amount = _d(amt[0]) if amt else (sub * _d(rate) / 100).quantize(CENT, rounding=ROUND_HALF_UP)
        tax_total += amount
        out.append(f"{label} @ {rate}%    {_money(amount, sym)}")
    total = _d(spec["total"]) if "total" in spec else sub + tax_total
    out.append(f"{spec.get('total_label', 'Grand Total')}    {_money(total, sym)}")
    if spec.get("currency"):
        out.append(f"All amounts in {spec['currency']}")
    return out


def write_pdf(spec: dict, path) -> Path:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfgen import canvas

    path = Path(path)
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica", 10)
    y = A4[1] - 60
    for line in invoice_lines(spec):
        c.drawString(50, y, line.replace("₹", "Rs."))  # base PDF fonts have no rupee glyph
        y -= 16
    c.save()
    return path


GST_OK = {
    "vendor": "Kestrel Office Supplies LLP", "number": "KOS/2026/0412", "date": "02/12/2026", "due": "17/12/2026",
    "symbol": "Rs.", "currency": "INR",
    "lines": [("A4 copier paper (box)", 10, "450.00"), ("Toner cartridge 85A", 2, "2,350.00"), ("Desk organiser", 3, "299.50")],
    "taxes": [("CGST", 9), ("SGST", 9)],
}
US_OK = {
    "vendor": "Bluefin Analytics Inc.", "title": "INVOICE", "number_label": "Invoice #", "number": "BA-10077",
    "date_label": "Date of Issue", "date": "Dec 3, 2026", "due": "Jan 2, 2027", "symbol": "$", "currency": "USD",
    "total_label": "Amount Due",
    "lines": [("Dashboard build (hours)", 12, "85.00"), ("Data source connector", 1, "400.00")],
    "taxes": [("Sales Tax", "8.25")],
}
BAD_MATH = {
    **GST_OK, "number": "KOS/2026/0419",
    "lines": [("A4 copier paper (box)", 10, "450.00", "4,950.00"), ("Toner cartridge 85A", 2, "2,350.00")],
}
BAD_GST = {
    **GST_OK, "vendor": "Harbor Freight Movers", "number": "HFM-7781",
    "lines": [("Local freight, Gurugram to Noida", 1, "12,000.00")],
    "taxes": [("IGST", 18), ("CGST", 9)],
}
DUPLICATE = {**GST_OK}

ALL = {
    "01_gst_ok.pdf": GST_OK,
    "02_us_ok.pdf": US_OK,
    "03_line_math_error.pdf": BAD_MATH,
    "04_igst_with_cgst.pdf": BAD_GST,
    "05_duplicate_of_01.pdf": DUPLICATE,
}


def write_all(folder) -> list[Path]:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    return [write_pdf(spec, folder / name) for name, spec in ALL.items()]


if __name__ == "__main__":
    import sys

    for p in write_all(sys.argv[1] if len(sys.argv) > 1 else "examples/invoices"):
        print(p)
