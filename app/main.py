"""HTTP layer: POST /extract, GET /health, and the upload page at /."""

import logging
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.extract import Result, extract
from app.layout import read_pdf

log = logging.getLogger("invoice-extractor")
app = FastAPI(title="Invoice field extraction", version="1.0.0")

MAX_BYTES = 20 * 1024 * 1024
PAGE = Path(__file__).parent / "static" / "index.html"


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def page() -> FileResponse:
    return FileResponse(PAGE, media_type="text/html")


@app.post("/extract")
async def extract_invoice(file: UploadFile) -> dict[str, Any]:
    data = await file.read(MAX_BYTES + 1)
    if not data:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 20 MB.")
    if not data.lstrip()[:5].startswith(b"%PDF"):
        raise HTTPException(status_code=415, detail="Expected a PDF file.")

    try:
        doc = read_pdf(data)
    except Exception:  # a damaged PDF should not take the service down
        log.exception("could not read PDF %s", file.filename)
        empty = Result()
        empty.values["vendor"] = "unknown"
        empty.warnings.append("The PDF could not be read; it may be damaged or encrypted.")
        return empty.as_json()

    try:
        return extract(doc)
    except Exception:
        log.exception("extraction failed for %s", file.filename)
        empty = Result()
        empty.values["vendor"] = "unknown"
        empty.warnings.append("Extraction failed on this document; nothing could be read reliably.")
        return empty.as_json()
