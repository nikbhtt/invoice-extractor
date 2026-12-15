from datetime import date
from decimal import Decimal as D
import json

import pytest

from invoicex import extract_file, parse_text, validate, validate_batch
from invoicex.cli import main
from invoicex.filler import OpenAICompatibleFiller, apply_filler
from invoicex.numbers import parse_amount, parse_date
from invoicex import samples


def codes(inv):
    return {i.code for i in inv.issues if i.severity == "error"}


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    return {p.name: p for p in samples.write_all(tmp_path_factory.mktemp("inv"))}


# ---- number and date parsing
@pytest.mark.parametrize("raw,expected", [
    ("Rs.1,23,456.78", D("123456.78")), ("$1,020.00", D("1020.00")), ("(250.00)", D("-250.00")),
    ("€ 99", D("99")), ("USD 1,537.15", D("1537.15")), ("abc", None),
])
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == expected


def test_parse_amount_decimal_comma():
    assert parse_amount("1.234,56", decimal_comma=True) == D("1234.56")


def test_dates_are_day_first_unless_told():
    assert parse_date("03/04/2026") == date(2026, 4, 3)
    assert parse_date("03/04/2026", us_dates=True) == date(2026, 3, 4)
    assert parse_date("Dec 3, 2026") == date(2026, 12, 3)
    assert parse_date("17-Dec-2026") == date(2026, 12, 17)


# ---- extraction from real PDFs
def test_gst_pdf_fields(pdfs):
    inv = extract_file(pdfs["01_gst_ok.pdf"])
    assert inv.vendor == "Kestrel Office Supplies LLP"
    assert inv.invoice_number == "KOS/2026/0412"
    assert inv.invoice_date == date(2026, 12, 2) and inv.due_date == date(2026, 12, 17)
    assert inv.currency == "INR"
    assert [l.description for l in inv.lines] == ["A4 copier paper (box)", "Toner cartridge 85A", "Desk organiser"]
    assert inv.subtotal == D("10098.50")
    assert [(t.label, t.rate, t.amount) for t in inv.taxes] == [("CGST", D(9), D("908.87")), ("SGST", D(9), D("908.87"))]
    assert inv.total == D("11916.24")
    assert inv.ok, inv.issues


def test_us_pdf_amount_due_and_sales_tax(pdfs):
    inv = extract_file(pdfs["02_us_ok.pdf"])
    assert inv.invoice_number == "BA-10077" and inv.currency == "USD"
    assert inv.invoice_date == date(2026, 12, 3) and inv.due_date == date(2027, 1, 2)
    assert inv.taxes[0].label == "SALES TAX" and inv.taxes[0].rate == D("8.25")
    assert inv.total == D("1537.15")
    assert inv.ok


def test_line_math_error_is_caught(pdfs):
    inv = extract_file(pdfs["03_line_math_error.pdf"])
    assert "LINE_MATH" in codes(inv)
    assert "4500.00" in next(i.message for i in inv.issues if i.code == "LINE_MATH")


def test_igst_with_cgst_is_caught(pdfs):
    assert "GST_SPLIT" in codes(extract_file(pdfs["04_igst_with_cgst.pdf"]))


def test_batch_flags_duplicate_payment(pdfs):
    invs = validate_batch([extract_file(p, check=False) for p in pdfs.values()])
    dup = [i.source for i in invs if "DUPLICATE_INVOICE" in codes(i)]
    assert sorted(dup) == ["01_gst_ok.pdf", "05_duplicate_of_01.pdf"]
    assert next(i for i in invs if i.source == "02_us_ok.pdf").ok


# ---- validation rules on text
BASE = """Acme Parts Co
INVOICE
Invoice No: AP-1
Invoice Date: 01/12/2026
Due Date: 15/12/2026
Description Qty Unit Price Amount
Bolts 100 0.50 50.00
Nuts 100 0.25 25.00
Subtotal 75.00
VAT @ 20% 15.00
Total 90.00
All amounts in GBP
"""


def test_clean_text_invoice_passes():
    assert validate(parse_text(BASE)).ok


def test_total_mismatch():
    inv = validate(parse_text(BASE.replace("Total 90.00", "Total 95.00")))
    assert "TOTAL_MISMATCH" in codes(inv)


def test_wrong_tax_rate_amount():
    inv = validate(parse_text(BASE.replace("VAT @ 20% 15.00", "VAT @ 20% 16.00").replace("Total 90.00", "Total 91.00")))
    assert codes(inv) == {"TAX_RATE_MISMATCH"}


def test_subtotal_mismatch():
    inv = validate(parse_text(BASE.replace("Subtotal 75.00", "Subtotal 70.00").replace("VAT @ 20% 15.00", "VAT @ 20% 14.00").replace("Total 90.00", "Total 84.00")))
    assert codes(inv) == {"SUBTOTAL_MISMATCH"}


def test_missing_required_fields_and_due_before_issue():
    text = BASE.replace("Invoice No: AP-1\n", "").replace("Due Date: 15/12/2026", "Due Date: 20/11/2026")
    inv = validate(parse_text(text))
    assert "MISSING_FIELD" in codes(inv)
    assert any(i.code == "DUE_BEFORE_ISSUE" for i in inv.issues)


def test_grand_total_beats_plain_total():
    text = BASE.replace("Total 90.00", "Total 90.00\nRound off 0.00\nGrand Total 90.00")
    assert parse_text(text).total == D("90.00")
    text = BASE.replace("Total 90.00", "Amount Due 90.00\nTotal 75.00")
    assert parse_text(text).total == D("90.00")


# ---- LLM fallback stays inside the checks
class FakeFiller:
    def __init__(self, answer):
        self.answer, self.asked = answer, None

    def fill(self, text, missing):
        self.asked = missing
        return self.answer


def test_filler_only_fills_gaps_and_is_marked():
    inv = parse_text(BASE.replace("Invoice No: AP-1\n", ""))
    f = FakeFiller({"invoice_number": "AP-1", "vendor": "Someone Else"})
    apply_filler(inv, BASE, f)
    assert f.asked == ["invoice_number"]  # vendor and the rest were already found
    assert inv.invoice_number == "AP-1" and inv.field_sources["invoice_number"] == "llm"
    assert inv.vendor == "Acme Parts Co"


def test_made_up_llm_total_still_fails_math():
    inv = parse_text(BASE.replace("Total 90.00\n", ""))
    apply_filler(inv, BASE, FakeFiller({"total": "120.00"}))
    assert "TOTAL_MISMATCH" in codes(validate(inv))


def test_filler_errors_do_not_break_extraction():
    class Boom:
        def fill(self, text, missing):
            raise TimeoutError
    inv = apply_filler(parse_text(BASE.replace("Invoice No: AP-1\n", "")), BASE, Boom())
    assert inv.invoice_number is None and inv.field_sources["llm_error"] == "TimeoutError"


def test_openai_compatible_filler_request(monkeypatch):
    sent = {}

    class Resp:
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return json.dumps({"choices": [{"message": {"content": json.dumps({"invoice_number": "X-9", "vendor": None})}}]}).encode()

    def fake_urlopen(req, timeout):
        sent["url"], sent["body"] = req.full_url, json.loads(req.data)
        return Resp()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    out = OpenAICompatibleFiller("http://llm.local/v1", "m", "k").fill("text", ["invoice_number", "vendor"])
    assert out == {"invoice_number": "X-9"}
    assert sent["url"] == "http://llm.local/v1/chat/completions" and sent["body"]["temperature"] == 0


# ---- CLI and API
def test_cli_json_csv_and_exit_code(pdfs, tmp_path):
    folder = next(iter(pdfs.values())).parent
    j, c = tmp_path / "out.json", tmp_path / "lines.csv"
    assert main([str(folder), "--json", str(j), "--csv", str(c)]) == 0
    assert main([str(folder), "--fail-on-error"]) == 1
    data = json.loads(j.read_text())
    assert len(data) == 5 and {d["source"]: d["ok"] for d in data}["02_us_ok.pdf"] is True
    assert c.read_text().count("\n") == 1 + 3 + 2 + 2 + 1 + 3


def test_api_extract(pdfs):
    from fastapi.testclient import TestClient
    from invoicex.api import app

    client = TestClient(app)
    r = client.post("/extract", files={"file": ("a.pdf", pdfs["02_us_ok.pdf"].read_bytes(), "application/pdf")})
    assert r.status_code == 200 and r.json()["total"] == "1537.15" and r.json()["ok"]
    assert client.post("/extract", files={"file": ("a.docx", b"x")}).status_code == 415
