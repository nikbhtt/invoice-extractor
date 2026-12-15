# invoicex: PDF invoices to checked, structured data

Accounts payable teams still key invoices in by hand, and the expensive mistakes are not typos.
They are a line where quantity times price doesn't equal the amount, GST charged at the wrong rate,
IGST and CGST on the same bill, or the same invoice paid twice because it arrived twice.

`invoicex` reads PDF (text layer) or text invoices, pulls out the header, line items, tax lines and
totals, and then **checks the math** so a person only looks at the invoices that need it.

```
$ invoicex examples/invoices
ERR 01_gst_ok.pdf                KOS/2026/0412      11916.24 INR
     error: DUPLICATE_INVOICE: invoice KOS/2026/0412 appears 2 times: 01_gst_ok.pdf, 05_duplicate_of_01.pdf
OK  02_us_ok.pdf                 BA-10077            1537.15 USD
ERR 03_line_math_error.pdf       KOS/2026/0419      11387.00 INR
     error: LINE_MATH: line 1 'A4 copier paper (box)': 10 x 450.00 = 4500.00, invoice says 4950.00
ERR 04_igst_with_cgst.pdf        HFM-7781           15240.00 INR
     error: GST_SPLIT: IGST (inter-state) and CGST/SGST (intra-state) on the same invoice
ERR 05_duplicate_of_01.pdf       KOS/2026/0412      11916.24 INR
     error: DUPLICATE_INVOICE: invoice KOS/2026/0412 appears 2 times: 01_gst_ok.pdf, 05_duplicate_of_01.pdf

5 invoices, 4 with errors
```

## What it extracts

| Field | Examples it understands |
|---|---|
| Invoice number | `Invoice No: KOS/2026/0412`, `Invoice #: BA-10077`, `Bill No.` |
| Dates | `02/12/2026` (day first by default, `--us-dates` to flip), `Dec 3, 2026`, `17-Dec-2026`, ISO |
| Vendor, bill-to | `From:` / `Vendor:` labels, or the name printed at the top |
| Line items | description, quantity, unit price, amount under a `Description ... Qty` header |
| Tax lines | CGST, SGST, UTGST, IGST, GST, VAT, Sales Tax, with the rate |
| Totals | Subtotal / Taxable value, and Grand Total / Amount Due (preferred over a bare "Total") |
| Money | `Rs.1,23,456.78` (Indian grouping), `$1,020.00`, `(250.00)` as negative, `--decimal-comma` for `1.234,56` |

## What it checks

| Code | Severity | Meaning |
|---|---|---|
| `LINE_MATH` | error | quantity x unit price does not equal the line amount |
| `SUBTOTAL_MISMATCH` | error | line items do not add up to the subtotal |
| `TAX_RATE_MISMATCH` | error | tax amount is not rate % of the subtotal |
| `TOTAL_MISMATCH` | error | subtotal + taxes does not equal the total |
| `GST_SPLIT` | error | IGST together with CGST/SGST, or CGST and SGST at different rates |
| `DUPLICATE_INVOICE` | error | same vendor and invoice number more than once in a batch |
| `POSSIBLE_DUPLICATE` | warning | same vendor, date and total under different numbers |
| `MISSING_FIELD` | error / warning | number, date or total missing (error); vendor or due date (warning) |
| `DUE_BEFORE_ISSUE`, `NON_POSITIVE_TOTAL`, `NO_LINE_ITEMS` | warning | worth a look |

A one-cent tolerance allows for normal rounding.

## Quick start

```bash
pip install -e ".[dev]"
python -m invoicex.samples examples/invoices     # five synthetic PDFs (made-up companies)
invoicex examples/invoices --json out.json --csv lines.csv
invoicex examples/invoices --fail-on-error        # exit 1 if any invoice has an error, for pipelines
pytest -q
```

HTTP API:

```bash
pip install -e ".[api]" && uvicorn invoicex.api:app
curl -F file=@examples/bluefin_invoice.txt localhost:8000/extract
```

## Optional LLM fallback

Some invoices put the number or date in odd places. With `--llm`, fields the rules could not find are
requested from any OpenAI-compatible endpoint (OpenAI, Azure OpenAI, Ollama, vLLM):

```bash
export INVOICEX_LLM_URL=http://localhost:11434/v1 INVOICEX_LLM_MODEL=llama3.1 INVOICEX_LLM_KEY=unused
invoicex invoices/ --llm
```

The model is kept on a short leash:
- it is only asked for the fields that are missing, never for ones the rules already found;
- its answers go through the same strict date and amount parsers, and are marked `"llm"` in `field_sources`;
- the same math checks run afterwards, so a made-up total still fails `TOTAL_MISMATCH`;
- a failed or slow model call is recorded and extraction carries on.

## Design choices

- **Rules first, model second.** Most invoices follow a handful of layouts. Rules are fast, free,
  deterministic and easy to explain to an auditor. The model only fills gaps.
- **Decimal, not float.** Money is parsed into `Decimal` and rounded half-up, so 0.1 + 0.2 problems
  never create false mismatches.
- **Checks are the product.** Extraction without validation just moves typing errors into a database.
- **Batch-level duplicate detection**, because the costliest AP error is paying the same invoice twice.
- **Scanned PDFs are refused clearly** ("no text layer, run OCR first") instead of returning empty data.

## Limits

- Needs a text layer. Scanned images need OCR first (for example Tesseract or a cloud OCR).
- Line items must be one row per item. Multi-line descriptions wrap into the next row and are skipped.
- Tested on synthetic invoices generated in `invoicex/samples.py`, not on real customer data.

## Project layout

```
invoicex/
  numbers.py   amounts, currencies and dates
  parse.py     rules that read invoice text
  validate.py  per-invoice and batch checks
  filler.py    optional OpenAI-compatible fallback for missing fields
  extract.py   PDF/text reading
  cli.py       command line
  api.py       FastAPI app
  samples.py   synthetic invoice PDFs for tests and demos
tests/         25 tests (real PDFs generated with reportlab)
```

MIT licensed. A demo / open-source project.
