from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional


@dataclass
class LineItem:
    description: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal


@dataclass
class TaxLine:
    label: str
    rate: Optional[Decimal]  # percent, e.g. Decimal("18")
    amount: Decimal


@dataclass
class Issue:
    code: str
    severity: str  # "error" or "warning"
    message: str


@dataclass
class Invoice:
    source: str = ""
    vendor: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[date] = None
    due_date: Optional[date] = None
    currency: Optional[str] = None
    bill_to: Optional[str] = None
    lines: list[LineItem] = field(default_factory=list)
    subtotal: Optional[Decimal] = None
    taxes: list[TaxLine] = field(default_factory=list)
    total: Optional[Decimal] = None
    # Where each header field came from: "text" (rules) or "llm" (fallback filler).
    field_sources: dict[str, str] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(i.severity == "error" for i in self.issues)

    def to_dict(self) -> dict:
        def conv(v):
            if isinstance(v, Decimal):
                return str(v)
            if isinstance(v, date):
                return v.isoformat()
            if isinstance(v, list):
                return [conv(x) for x in v]
            if isinstance(v, dict):
                return {k: conv(x) for k, x in v.items()}
            return v

        d = {k: conv(v) for k, v in asdict(self).items()}
        d["ok"] = self.ok
        return d
