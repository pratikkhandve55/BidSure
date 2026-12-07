from contextlib import asynccontextmanager
import os
from alembic import command
from alembic.config import Config as MigrationConfig
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from . import admin, auth, document_verification, procurement, readside, reports
from . import verification
from .db import MODE, ROOT, Session, now
from .models import Document, Job
from .seed import seed
from .document_verification import seed_and_prepare
from .verification_crypto import ensure_encryption_ready
from .rules import evaluate
from .models import Bid


@asynccontextmanager
async def lifespan(app):
    ensure_encryption_ready()
    command.upgrade(MigrationConfig(str(ROOT / "alembic.ini")), "head")
    with Session() as db:
        seed(db)
        seed_and_prepare(db)
        for job in db.scalars(
            select(Job).where(Job.state.in_(["Queued", "Extracting"]))
        ):
            job.state = "Failed"
            job.error = "Worker interrupted. Retry document processing."
            job.updated_at = now()
            d = db.get(Document, job.document_id)
            d.status = job.state
            d.error = job.error
            if d.bid_id:
                evaluate(db, db.get(Bid, d.bid_id))
        db.commit()
    yield


app = FastAPI(
    title="BidSure AI",
    version="1.0.0",
    description="Procurement evidence, tender-specific local checks and human decisions.",
    lifespan=lifespan,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv(
        "CORS_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173"
    ).split(","),
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(IntegrityError)
async def conflict(request: Request, exc: IntegrityError):
    return JSONResponse(
        status_code=409,
        content={
            "detail": "This record changed or already exists. Refresh and try again."
        },
    )


@app.get("/api/v1/health")
def health():
    with Session() as db:
        db.execute(select(1))
    return {
        "status": "Operational",
        "mode": MODE,
        "external_verification": (
            "Adapter configured" if verification.provider else "Disconnected"
        ),
    }


app.include_router(document_verification.router, prefix="/api/v1")

for module in [auth, admin, procurement, reports, readside]:
    app.include_router(module.router, prefix="/api/v1")
