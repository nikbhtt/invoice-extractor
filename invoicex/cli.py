from __future__ import annotations

import argparse
import csv
import json
import sys

from .extract import collect, extract_file
from .validate import validate_batch


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="invoicex", description="Extract and check PDF/text invoices.")
    ap.add_argument("paths", nargs="+", help="invoice files or folders (.pdf, .txt)")
    ap.add_argument("--json", dest="json_out", help="write all invoices as JSON here")
    ap.add_argument("--csv", dest="csv_out", help="write one row per line item here")
    ap.add_argument("--us-dates", action="store_true", help="read 03/04/2026 as March 4")
    ap.add_argument("--decimal-comma", action="store_true", help="read 1.234,56 as 1234.56")
    ap.add_argument("--llm", action="store_true", help="fill missing header fields with an OpenAI-compatible model (INVOICEX_LLM_URL/MODEL/KEY)")
    ap.add_argument("--fail-on-error", action="store_true", help="exit 1 if any invoice has an error")
    a = ap.parse_args(argv)

    filler = None
    if a.llm:
        from .filler import OpenAICompatibleFiller
        filler = OpenAICompatibleFiller()

    files = collect(a.paths)
    if not files:
        print("no .pdf or .txt invoices found", file=sys.stderr)
        return 2
    invoices = []
    for f in files:
        try:
            invoices.append(extract_file(f, filler=filler, us_dates=a.us_dates, decimal_comma=a.decimal_comma, check=False))
        except ValueError as exc:
            print(f"skip {exc}", file=sys.stderr)
    validate_batch(invoices)

    for inv in invoices:
        mark = "OK " if inv.ok else "ERR"
        print(f"{mark} {inv.source:<28} {inv.invoice_number or '-':<14} {inv.total if inv.total is not None else '-':>12} {inv.currency or ''}")
        for iss in inv.issues:
            if iss.severity == "error" or iss.code != "MISSING_FIELD":
                print(f"     {iss.severity}: {iss.code}: {iss.message}")
    bad = sum(not i.ok for i in invoices)
    print(f"\n{len(invoices)} invoices, {bad} with errors")

    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            json.dump([i.to_dict() for i in invoices], fh, indent=2)
    if a.csv_out:
        with open(a.csv_out, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["source", "invoice_number", "vendor", "invoice_date", "description", "quantity", "unit_price", "amount"])
            for inv in invoices:
                for li in inv.lines:
                    w.writerow([inv.source, inv.invoice_number, inv.vendor, inv.invoice_date, li.description, li.quantity, li.unit_price, li.amount])
    return 1 if (a.fail_on_error and bad) else 0


if __name__ == "__main__":
    raise SystemExit(main())
