# BidSure AI

BidSure AI is a procurement workspace for vendors, officers and administrators. Officers can publish tenders with their own evidence requirements, trace each bid finding back to a document, request clarification and record a final decision.

## Windows setup

Use Python 3.11 and Node.js 22.12 or newer. On this workstation, Python 3.11 is available in the current user's local Programs directory. The existing workspace already has dependencies and English OCR data installed.

**First-time setup on a fresh checkout**

```powershell
Set-Location "$env:USERPROFILE\Desktop\Bidsure"
$python311 = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe'
if (Test-Path $python311) {
    & $python311 -m venv backend\.venv
} else {
    py -3.11 -m venv backend\.venv
}
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\scripts\setup-ocr.ps1
.\backend\.venv\Scripts\python.exe scripts\ocr\check.py
if (!(Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
if (!(Test-Path frontend\.env)) { Copy-Item frontend\.env.example frontend\.env }
Push-Location frontend
npm.cmd ci
Pop-Location
```

The OCR setup downloads a checksum-pinned English model. The API applies Alembic migrations on startup. The first demo startup also generates the synthetic records and supporting documents.

**Start the backend in one PowerShell terminal**

```powershell
Set-Location "$env:USERPROFILE\Desktop\Bidsure\backend"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Start the frontend in a second terminal**

```powershell
Set-Location "$env:USERPROFILE\Desktop\Bidsure\frontend"
npm.cmd run dev
```

Open the [procurement workspace](http://127.0.0.1:5173/). FastAPI serves the [interactive API reference](http://127.0.0.1:8000/api/docs) and [OpenAPI schema](http://127.0.0.1:8000/api/openapi.json). The repository also includes an [API guide](docs/API.md).

## PAN and GST PDF verification

The PAN/GST OCR pipeline now runs inside the authenticated workspace API on
port 8000 and writes to the same SQLAlchemy database as accounts and bids. The
PDF bytes are processed in memory and are not retained. Each attempt stores
encrypted extracted fields, rule results, user, time and status. Identifier
lookup uses a keyed digest. Local demo startup seeds fictional trusted PAN and
GST references; it does not contact government registries.

An identifier absent from the trusted registry becomes a `pending_review`
candidate. Re-uploading it creates another attempt and leaves the reference
pending. An officer or administrator must check an independent source and
approve corrected reference fields before future uploads can return `verified`.
Review endpoints are available in `/api/docs`:

- `GET /api/v1/verification/records?status=pending_review`
- `POST /api/v1/verification/records/{record_id}/approve`
- `POST /api/v1/verification/records/{record_id}/reject`

### macOS setup and run

From the project root, prepare the backend and frontend once:

```sh
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
deactivate

cd ../frontend
npm ci
cp .env.example .env.local
```

Start the workspace API in one Terminal:

```sh
cd backend
source .venv/bin/activate
python -m uvicorn app.main:app --reload --port 8000
```

Start the frontend in another Terminal:

```sh
cd frontend
npm run dev
```

Sign in, then open `http://127.0.0.1:5173/verify`. The first demo startup
creates a local encryption key under the ignored `.data` directory. Keep that
key with its database; losing it makes stored verification fields unreadable.

## Demonstration accounts

| Role | Email | Password |
| --- | --- | --- |
| Procurement officer | officer@bidsure.demo | BidSure-Demo-2026! |
| Vendor | vendor@bidsure.demo | BidSure-Demo-2026! |
| Administrator | admin@bidsure.demo | BidSure-Demo-2026! |

A new demo browser session opens the officer dashboard. The account menu switches between the three demonstration identities. Signing out opens the normal email and password form.

The initial dataset contains 16 fictional tenders, 14 fictional suppliers and 66 submitted bids. Examples cover matching evidence, missing documents, expiry, organization mismatch, a degraded scan, manual review and disconnected registries. The seed processes the actual generated PDF and image bytes. Dashboard metrics come from the resulting database records.

For a demonstration, create a tender with a mandatory PAN requirement and publish it. Switch to the vendor account, open the tender, review eligibility and save the declaration. The vendor can download its own fictional PAN evidence from the document register and upload it to the new bid. After submission, switch to the officer account, expand the requirement, inspect the source document and record a decision. Open Reports to export the evaluation. Administrators can restore the fictional records through **Settings → Reset demo data**.

## Implemented modules

| Area | Workflows |
| --- | --- |
| Identity and organizations | Registration, password login and recovery, rotating refresh tokens, profile editing, organization information, account activation and role management |
| Dashboards | Role-specific metrics, activity and evaluation charts, compliance distribution, queues, deadlines, submissions and recent activity |
| Tenders and discovery | Creation wizard, eligibility rules, mandatory and optional categories, effective dates and sector conditions, attachments, publication, closure, archiving, draft deletion, search and filters |
| Submissions | Organization declarations, drafts, private uploads, replacement history, completeness checks, timestamped acknowledgement, clarification and resubmission |
| Documents and extraction | PDF/image preview and download, embedded text, Tesseract, normalization, page evidence, transparent classification, processing history, retry, queued cancellation and officer correction |
| Compliance and risk | Format, consistency, expiry, threshold and expected-value checks, registry availability, individual reviews, configurable risk weights and evidence-linked reasons |
| Comparison and decisions | Within-tender ranking, mandatory eligibility first, weighted optional evidence, clarification, additional documents, hold, manual review, approval and rejection |
| Reports | Bid compliance, tender evaluation, vendor verification, missing documents, risk assessment, supplier comparison and audit history in PDF and CSV |
| Administration | Users, organizations, document categories, weights, source directory, upload and reminder policies, download auditing, notifications, announcements and help |

## Configuration

The backend loads `backend/.env`. Vite reads `frontend/.env` at startup or build time.

| Setting | Purpose |
| --- | --- |
| `BIDSURE_MODE` | `demo` provisions fictional records and demonstration logins. `live` starts an independent workspace for real accounts. |
| `DATABASE_URL` | Set a dedicated PostgreSQL connection URL for deployment. The local default is SQLite inside the selected mode directory. |
| `BIDSURE_DATA_DIR` | Parent of private files, reports, database and local demo encryption key. Defaults to `backend/.data`. |
| `JWT_SECRET` | Required in live mode. Use a long random value. Demo mode creates a local key on first startup. |
| `VERIFICATION_ENCRYPTION_KEY` | Required in live mode to encrypt stored PAN/GST fields. Generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`; keep it in a secret manager and back it up with the database. |
| `CORS_ORIGINS` | Comma-separated frontend origins permitted to call the API. |
| `TESSDATA_PREFIX` | Optional directory containing `eng.traineddata`. The default is `.runtime/tessdata` under the workspace. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, `SMTP_USER`, `SMTP_PASSWORD`, `PUBLIC_APP_URL` | STARTTLS mail delivery and frontend URL for password resets. Demo mode can show a local reset link for the three demonstration identities. |
| `BIDSURE_REGISTRY_ADAPTER` | Optional live-only import path for an authorized Python provider. Supply its credentials through deployment secrets. |
| `VITE_API_BASE_URL` | Defaults to `/api/v1`. Set an absolute API base before building if the frontend and API have separate origins. |
| `BIDSURE_API_PROXY` | Optional shell environment variable for the Vite proxy target. The default points to the local API on port 8000. |

For a live workspace, provision a separate PostgreSQL database, set `BIDSURE_MODE=live`, configure `DATABASE_URL` with the `postgresql+psycopg` driver and set `JWT_SECRET`. From the backend directory, run the following once to create the first administrator.

```powershell
.\.venv\Scripts\python.exe -m app.bootstrap
```

Administrators can promote registered users to officers. A database mode marker guards against accidental reuse between live and demonstration configurations.

## Source layout

| Directory | Contents |
| --- | --- |
| `frontend/src` | React/TypeScript screens, central authenticated API client, role routing, charts and forms |
| `backend/app` | FastAPI routes, Pydantic contracts, SQLAlchemy models, authorization, PAN/GST extraction and persistent trusted-reference workflows, processing, rule evaluation, reporting and seed generation |
| `backend/migrations/versions` | Relational schema, external verification logs, encrypted trusted references and document-attempt migrations |
| `scripts/ocr` | Isolated Tesseract page worker and independent readback check |
| `backend/tests`, `frontend/tests` | API integration tests and browser workflows |

## Validation

| Check | Result |
| --- | --- |
| Python 3.11 with SQLite | 17 API and evidence tests passed |
| Python 3.11 with PostgreSQL 18 | The same 17 tests passed on a temporary, separately initialized cluster |
| OCR | Real PNG and scanned-PDF readback, low-confidence fields, embedded PDF extraction, failure, retry and interrupted-job recovery exercised |
| Production-build browser tests | 4 scenarios passed in Chrome, covering isolated demo reset, desktop/mobile navigation, officer publication, vendor submission, evidence preview, final decision, report download, role restrictions, registration and password reset |
| Reports | All seven report types generated in PDF and CSV. Multi-page PDF pagination, Unicode text and CSV formula handling checked. |
| Frontend build | TypeScript check and Vite production build passed |

Run these commands from the indicated directories.

```powershell
# From backend
.\.venv\Scripts\python.exe -m pytest -q

# From frontend
npm.cmd run build
npm.cmd test
```

Playwright uses an isolated database and temporary services on ports 8001 and 5174. It detects installed Chrome on Windows. Set `BIDSURE_BROWSER` to another Chromium executable or install Playwright Chromium with `npx.cmd playwright install chromium`. To test the built frontend, build first, set `$env:BIDSURE_TEST_BUILD='1'`, and run `npm.cmd test`.

To exercise PostgreSQL from the project root, supply the installed server binary directory. The harness creates a temporary cluster, generated password and free loopback port, then shuts the cluster down.

```powershell
.\backend\.venv\Scripts\python.exe scripts\test_postgres.py --bin 'C:\Program Files\PostgreSQL\18\bin'
```

## Integration status and operating limits

- Government registries and GeM require provider authorization. The supplied source directory is disconnected. The adapter contract records the source, response reference, time and outcome. Its transport and provenance were tested with a controlled fixture. No government service was contacted.
- Classification uses transparent text rules and an explicitly uncertain uploader-category fallback. A trained MobileNetV2 model was unavailable. English OCR and labelled-field extraction can require officer correction for unfamiliar layouts or poor scans.
- Private files use local storage. S3-compatible storage is an extension point. SMTP delivery requires a configured mail account.
- Run one API worker for this version. Two document jobs can execute concurrently in-process. Startup marks interrupted jobs as failed for retry. Multi-instance operation would require a shared queue and separate workers.
- The workspace snapshot is designed for demonstration-scale data. Large portfolios would benefit from incremental loading and server-side aggregates. A hosted deployment also needs TLS, backups and an operating policy for sensitive records.
- Compliance outcomes describe the checks performed on submitted evidence. Final procurement decisions require an authorized officer.
