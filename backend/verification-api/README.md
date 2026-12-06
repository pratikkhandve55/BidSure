# PAN/GST verification API (learning prototype)

This folder holds the Python API that the React frontend can call. It has a
health endpoint and a PAN PDF extraction slice. It reads selectable text or
uses local Tesseract OCR for a scanned one-page PDF, then looks for a
PAN-shaped value. It extracts labeled name/date fields, applies basic PAN
structure rules, and checks a local synthetic SQLite fixture.

## Technologies in this milestone

- **FastAPI** defines HTTP endpoints in Python and generates interactive API
  documentation at `/docs`.
- **Uvicorn** runs the FastAPI application as a local web server.
- **CORS middleware** permits the Vite development page at `localhost:5173` to
  call this API at `localhost:8001`. Browsers enforce this boundary; it is not
  user authentication or authorization.
- **PyMuPDF** opens PDFs and reads text. Its OCR method works with local
  Tesseract language data to recognize text that exists as pixels.
- **SQLite** is the built-in Python database used for a tiny local mock registry.
  It requires no separate database server and must only contain synthetic test
  records in this prototype.

## Run locally on macOS

From this `backend/verification-api` folder:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8001
```

Then open:

- Health check: <http://127.0.0.1:8001/api/v1/health>
- Interactive API docs: <http://127.0.0.1:8001/docs>

On macOS, install the separate OCR engine with Homebrew if needed:

```sh
brew install tesseract
```

Set the language-data path in the same terminal before starting Uvicorn:

```sh
export TESSDATA_PREFIX="$(brew --prefix tesseract)/share/tessdata"
```

If the server was already running when `requirements.txt` changed, stop it with
`Ctrl+C`, run `python -m pip install -r requirements.txt` again, then restart
Uvicorn.

## Current PAN extraction endpoint

`POST /api/v1/documents/pan/extract` accepts a multipart form field named
`file`. It checks that the content is a PDF, enforces the 5 MB and one-page
limits, reads the PDF text layer (or OCRs it if that is empty), and returns a
PAN-shaped candidate if exactly one is found. The application does not retain
the PDF, extracted values, or a verification result in its own storage or
database.

The endpoint creates `backend/verification-api/data/mock_pan_registry.sqlite3` on first lookup
and inserts one fictional test row (`ABCPM1234D`, `SAMPLE MEHTA`, `1990-01-15`).
The row is only for a repeatable demo. The app compares extracted values with
this local fixture; it does not query a government registry. The PDF and
extracted fields are not written to the database. The frontend masks the PAN
candidate in its result card.

The automatic outcomes distinguish a local mock match, a local mock mismatch,
no mock record, format failure, and resubmission when required fields are
unclear. These results are not official verification.

The local rules check the 10-character pattern, an allowed holder-type code,
the serial number range, and the PAN name-initial relationship when the OCR
name makes that comparison possible. They do not calculate the final PAN check
digit or establish validity with the Income Tax Department.

The virtual environment keeps this project's Python packages separate from
other Python projects on your computer. Do not commit `.venv/`.
