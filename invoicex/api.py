"""Small HTTP API: POST an invoice file, get checked JSON back."""
from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile

from .extract import SUPPORTED, extract_file

app = FastAPI(title="invoicex", version="0.1.0")
MAX_BYTES = 10 * 1024 * 1024


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/extract")
async def extract(file: UploadFile):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in SUPPORTED:
        raise HTTPException(415, f"send a .pdf or .txt file, not '{suffix or 'unknown'}'")
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "file larger than 10 MB")
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / f"upload{suffix}"
        p.write_bytes(data)
        try:
            inv = extract_file(p)
        except ValueError as exc:
            raise HTTPException(422, str(exc))
    inv.source = file.filename or inv.source
    return inv.to_dict()
