"""Optional LLM fallback for header fields the rules could not find.

The model only fills gaps. Whatever it returns is parsed with the same strict parsers as
text fields, marked with source "llm", and then checked by the same validation, so a
made-up total still fails the math check instead of slipping through.
"""
from __future__ import annotations

import json
import os
import urllib.request
from typing import Protocol

from .models import Invoice
from .numbers import parse_amount, parse_date

FILLABLE = ("vendor", "invoice_number", "invoice_date", "due_date", "total", "currency")


class Filler(Protocol):
    def fill(self, text: str, missing: list[str]) -> dict[str, str]: ...


class OpenAICompatibleFiller:
    """Calls any OpenAI-compatible /chat/completions endpoint (OpenAI, Azure, Ollama, vLLM)."""

    def __init__(self, base_url: str | None = None, model: str | None = None, api_key: str | None = None, timeout: float = 30):
        self.base_url = (base_url or os.environ.get("INVOICEX_LLM_URL", "")).rstrip("/")
        self.model = model or os.environ.get("INVOICEX_LLM_MODEL", "")
        self.api_key = api_key or os.environ.get("INVOICEX_LLM_KEY", "")
        self.timeout = timeout
        if not self.base_url or not self.model:
            raise ValueError("set INVOICEX_LLM_URL and INVOICEX_LLM_MODEL to use the LLM fallback")

    def fill(self, text: str, missing: list[str]) -> dict[str, str]:
        prompt = (
            "Read this invoice text and return a JSON object with only these keys: "
            + ", ".join(missing)
            + ". Use null when a value is not printed on the invoice. Never guess. Dates as YYYY-MM-DD.\n\n"
            + text[:6000]
        )
        body = json.dumps({
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }).encode()
        req = urllib.request.Request(f"{self.base_url}/chat/completions", data=body, headers={
            "Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.load(resp)
        content = data["choices"][0]["message"]["content"]
        out = json.loads(content)
        return {k: v for k, v in out.items() if k in missing and v not in (None, "")}


def apply_filler(inv: Invoice, text: str, filler: Filler) -> Invoice:
    missing = [f for f in FILLABLE if getattr(inv, f) in (None, "")]
    if not missing:
        return inv
    try:
        got = filler.fill(text, missing)
    except Exception as exc:  # a broken model call must never break extraction
        inv.field_sources["llm_error"] = type(exc).__name__
        return inv
    for key, raw in got.items():
        if key not in missing:
            continue
        if key in ("invoice_date", "due_date"):
            value = parse_date(str(raw))
        elif key == "total":
            value = parse_amount(str(raw))
        else:
            value = str(raw).strip()[:120] or None
        if value is not None:
            setattr(inv, key, value)
            inv.field_sources[key] = "llm"
    return inv
