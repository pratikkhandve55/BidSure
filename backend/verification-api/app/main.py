from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app.pan_extraction import MAX_PAN_PDF_BYTES
from app.pan_pipeline import process_pan_pdf
from app.gst_pipeline import MAX_GST_PDF_BYTES, process_gst_pdf

app = FastAPI(
    title="BidSure AI API",
    description="Learning prototype API for bid document verification.",
    version="0.1.0",
)

# Vite serves the local frontend on port 5173 by default. CORS allows that
# browser page to call this API while we develop locally.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

@app.get("/api/v1/health", tags=["system"])
async def health_check() -> dict[str, str]:
    """Return a small response so the frontend can confirm the API is running."""
    return {"status": "ok", "service": "bidsure-api"}


@app.post("/api/v1/documents/pan/extract", tags=["documents"])
async def extract_pan_from_pdf(file: UploadFile = File(...)) -> dict[str, object]:
    """Extract PAN fields, run local rules, and compare with a synthetic registry."""
    if file.content_type not in {"application/pdf", "application/octet-stream"}:
        raise HTTPException(status_code=415, detail="Upload a PDF file.")

    contents = await file.read(MAX_PAN_PDF_BYTES + 1)
    if len(contents) > MAX_PAN_PDF_BYTES:
        raise HTTPException(status_code=413, detail="PDF exceeds the 5 MB limit.")
    if not contents.startswith(b"%PDF-"):
        raise HTTPException(status_code=415, detail="The uploaded file is not a valid PDF.")

    return process_pan_pdf(contents)


@app.post("/api/v1/documents/gst/extract", tags=["documents"])
async def extract_gst_from_pdf(file: UploadFile = File(...)) -> dict[str, object]:
    """Extract GST registration details and compare them with synthetic data."""
    if file.content_type not in {"application/pdf", "application/octet-stream"}:
        raise HTTPException(status_code=415, detail="Upload a PDF file.")

    contents = await file.read(MAX_GST_PDF_BYTES + 1)
    if len(contents) > MAX_GST_PDF_BYTES:
        raise HTTPException(status_code=413, detail="GST PDF exceeds the 5 MB limit.")
    if not contents.startswith(b"%PDF-"):
        raise HTTPException(status_code=415, detail="The uploaded file is not a valid PDF.")

    return process_gst_pdf(contents)
