from __future__ import annotations

from pathlib import Path
from typing import Optional

from .filler import Filler, apply_filler
from .models import Invoice
from .parse import parse_text
from .validate import validate

SUPPORTED = {".pdf", ".txt"}


def read_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        import pdfplumber

        with pdfplumber.open(path) as pdf:
            pages = [p.extract_text() or "" for p in pdf.pages]
        text = "\n".join(pages)
        if not text.strip():
            raise ValueError(f"{path.name}: no text layer (scanned image?). Run OCR first.")
        return text
    return path.read_text(encoding="utf-8", errors="replace")


def extract_file(path, filler: Optional[Filler] = None, us_dates: bool = False,
                 decimal_comma: bool = False, check: bool = True) -> Invoice:
    path = Path(path)
    text = read_text(path)
    inv = parse_text(text, source=path.name, us_dates=us_dates, decimal_comma=decimal_comma)
    if filler is not None:
        apply_filler(inv, text, filler)
    return validate(inv) if check else inv


def collect(paths) -> list[Path]:
    files: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            files += sorted(f for f in p.rglob("*") if f.suffix.lower() in SUPPORTED)
        elif p.suffix.lower() in SUPPORTED:
            files.append(p)
    return files
