"""Authenticated PAN/GST extraction, persistence, and trusted-record checks."""

import re
import unicodedata
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import current
from .db import MODE, db_session, now
from .models import User, VerificationAttempt, VerifiedDocumentRecord
from .utils import audit, fail, staff
from .verification_crypto import decrypt_fields, encrypt_fields, identifier_digest
from .verification_extraction.gst_pipeline import (
    GSTIN_SHAPE,
    _gstin_checksum_is_valid,
    process_gst_pdf,
)
from .verification_extraction.mock_registry import GST_SEED_RECORD, SEED_RECORD
from .verification_extraction.pan_extraction import validate_pan_rules
from .verification_extraction.pan_pipeline import process_pan_pdf

router = APIRouter(tags=["PAN/GST document verification"])
MAX_PDF_BYTES = 5 * 1024 * 1024


class RegistryApproval(BaseModel):
    fields: dict[str, str] = Field(min_length=1)
    provenance: str = Field(min_length=8, max_length=500)


class RegistryRejection(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


def seed_demo_registry(db: Session) -> None:
    """Insert fictional reference records only in the isolated demo database."""
    if MODE != "demo":
        return
    pan, pan_name, pan_date = SEED_RECORD
    gstin, legal_name, trade_name, status, state_code, registration_date = GST_SEED_RECORD
    fixtures = [
        (
            "pan",
            pan,
            {
                "pan_number": pan,
                "holder_name": pan_name,
                "date_of_birth_or_incorporation": pan_date,
            },
        ),
        (
            "gst",
            gstin,
            {
                "gstin": gstin,
                "legal_name": legal_name,
                "trade_name": trade_name,
                "registration_status": status,
                "state_code": state_code,
                "date_of_liability": registration_date,
            },
        ),
    ]
    for kind, identifier, fields in fixtures:
        digest = identifier_digest(kind, identifier)
        record = db.scalar(
            select(VerifiedDocumentRecord).where(
                VerifiedDocumentRecord.document_type == kind,
                VerifiedDocumentRecord.identifier_digest == digest,
            )
        )
        if record is None:
            db.add(
                VerifiedDocumentRecord(
                    document_type=kind,
                    identifier_digest=digest,
                    status="approved",
                    source="synthetic_seed",
                    encrypted_fields=encrypt_fields(fields),
                    provenance="Fictional local test fixture; not an official registry.",
                    approved_at=now(),
                )
            )
    db.flush()


def _clean(value: object) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).upper()
    return "".join(char for char in text if char.isalnum())


def _date_key(value: object) -> str:
    raw = str(value or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    return _clean(raw)


def _identifier(kind: str, fields: dict[str, object]) -> str | None:
    key = "pan_number" if kind == "pan" else "gstin"
    value = fields.get(key)
    if not isinstance(value, str):
        return None
    normalized = "".join(value.upper().split())
    pattern = r"[A-Z]{5}[0-9]{4}[A-Z]" if kind == "pan" else GSTIN_SHAPE.pattern
    return normalized if re.fullmatch(pattern, normalized) else None


def _pattern_passed(kind: str, result: dict[str, object]) -> bool:
    checks = result.get("checks", {})
    if not isinstance(checks, dict):
        return False
    if kind == "pan":
        return all(
            checks.get(key) == "pass"
            for key in ("pan_shape", "holder_type_code", "serial_range")
        )
    candidate = result.get("fields", {}).get("gstin")  # type: ignore[union-attr]
    return bool(
        checks.get("gstin_candidate") == "pass"
        and checks.get("gstin_structure") == "pass"
        and checks.get("gstin_checksum") == "pass"
        and checks.get("embedded_pan_structure") == "pass"
        and isinstance(candidate, str)
        and GSTIN_SHAPE.fullmatch(candidate)
        and _gstin_checksum_is_valid(candidate)
    )


def _compare(kind: str, submitted: dict[str, object], trusted: dict[str, object]) -> tuple[str, dict[str, str]]:
    if kind == "pan":
        fields = (
            ("holder_name", "holder_name", _clean),
            (
                "date_of_birth_or_incorporation",
                "date_of_birth_or_incorporation",
                _date_key,
            ),
        )
        checks = {"identifier_match": "match"}
    else:
        fields = (
            ("legal_name", "legal_name", _clean),
            ("date_of_liability", "date_of_liability", _date_key),
        )
        submitted_gstin = str(submitted.get("gstin") or "")
        expected_state = str(trusted.get("state_code") or str(trusted.get("gstin") or "")[:2])
        checks = {
            "identifier_match": "match",
            "state_code_match": "match" if submitted_gstin[:2] == expected_state else "mismatch",
            "registration_status": "active"
            if str(trusted.get("registration_status", "active")).casefold() == "active"
            else "inactive",
        }

    missing = False
    mismatch = any(value == "mismatch" or value == "inactive" for value in checks.values())
    for submitted_key, trusted_key, normalizer in fields:
        left = submitted.get(submitted_key)
        right = trusted.get(trusted_key)
        if left is None or right is None or not str(left).strip() or not str(right).strip():
            missing = True
            checks[f"{submitted_key}_match"] = "not_checked"
        else:
            matched = normalizer(left) == normalizer(right)
            checks[f"{submitted_key}_match"] = "match" if matched else "mismatch"
            mismatch = mismatch or not matched
    if mismatch:
        return "mismatch", checks
    if missing:
        return "needs_resubmission", checks
    return "verified", checks


def _reviewer_only(user: User) -> None:
    staff(user)


def _record_attempt(
    db: Session,
    user: User,
    kind: str,
    result: dict[str, object],
    registry: VerifiedDocumentRecord | None,
    digest: str | None,
) -> VerificationAttempt:
    fields = result.get("fields", {})
    checks = result.get("checks", {})
    attempt = VerificationAttempt(
        registry_id=registry.id if registry else None,
        uploaded_by=user.id,
        document_type=kind,
        identifier_digest=digest,
        encrypted_fields=encrypt_fields(fields if isinstance(fields, dict) else {}),
        checks=checks if isinstance(checks, dict) else {},
        status=str(result.get("status", "needs_resubmission")),
        message=str(result.get("message", "")),
        extractor_version=str(result.get("extractor_version", "")),
        ocr_used=bool(result.get("ocr_used", False)),
    )
    db.add(attempt)
    db.flush()
    return attempt


@router.post("/documents/{kind}/extract")
async def extract_and_verify_document(
    kind: Literal["pan", "gst"],
    file: UploadFile = File(...),
    db: Session = Depends(db_session),
    user: User = Depends(current),
):
    if file.content_type not in {"application/pdf", "application/octet-stream"}:
        fail("Upload a PDF file.", 415)
    contents = await file.read(MAX_PDF_BYTES + 1)
    if len(contents) > MAX_PDF_BYTES:
        fail("PDF exceeds the 5 MB limit.", 413)
    if not contents.startswith(b"%PDF-"):
        fail("The uploaded file is not a valid PDF.", 415)

    result = (
        process_pan_pdf(contents, compare_registry=False)
        if kind == "pan"
        else process_gst_pdf(contents, compare_registry=False)
    )
    fields = result.get("fields", {})
    fields = fields if isinstance(fields, dict) else {}
    identifier = _identifier(kind, fields)
    digest = identifier_digest(kind, identifier) if identifier else None
    registry = None

    if not _pattern_passed(kind, result) or identifier is None:
        result["checks"]["trusted_registry"] = "not_checked"
    else:
        registry = db.scalar(
            select(VerifiedDocumentRecord).where(
                VerifiedDocumentRecord.document_type == kind,
                VerifiedDocumentRecord.identifier_digest == digest,
            )
        )
        if registry is None:
            registry = VerifiedDocumentRecord(
                document_type=kind,
                identifier_digest=digest,
                status="pending_review",
                source="upload_candidate",
                encrypted_fields=encrypt_fields(fields),
                provenance="Extracted from an upload; awaiting independent review.",
                created_by=user.id,
            )
            db.add(registry)
            db.flush()
            result["status"] = "manual_review"
            result["message"] = (
                "Pattern checks passed. No trusted record exists; this attempt was saved for review. "
                "Uploading it again will remain pending until the record is approved."
            )
            result["checks"]["trusted_registry"] = "not_found_pending_review"
        elif registry.status == "pending_review":
            # Keep the first candidate as the record, but refresh its encrypted
            # extracted fields with the latest valid upload. A reviewer can
            # then inspect all attempts and approve the corrected candidate.
            registry.encrypted_fields = encrypt_fields(fields)
            result["status"] = "manual_review"
            result["message"] = (
                "A matching identifier has an unapproved candidate. This attempt remains pending review."
            )
            result["checks"]["trusted_registry"] = "pending_review"
        elif registry.status == "rejected":
            result["status"] = "mismatch"
            result["message"] = "The identifier has a rejected reference record; contact the reviewer."
            result["checks"]["trusted_registry"] = "rejected"
        else:
            trusted_fields = decrypt_fields(registry.encrypted_fields)
            comparison, match_checks = _compare(kind, fields, trusted_fields)
            result["checks"].update(match_checks)
            result["checks"]["trusted_registry"] = "approved_record_found"
            uncertain_pan_name = kind == "pan" and (
                result.get("name_ocr_conflict") is True
                or result["checks"].get("name_initial") != "pass"
            )
            if comparison == "verified" and not uncertain_pan_name:
                result["status"] = "verified"
                result["message"] = "Extracted fields match the approved trusted record."
            elif uncertain_pan_name:
                result["status"] = "needs_resubmission"
                result["message"] = "The PAN name OCR is uncertain; upload a clearer scan before verification."
            elif comparison == "mismatch":
                result["status"] = "mismatch"
                result["message"] = "One or more extracted fields differ from the approved trusted record."
            else:
                result["status"] = "needs_resubmission"
                result["message"] = "The trusted record exists, but one or more required fields could not be read clearly."

    attempt = _record_attempt(db, user, kind, result, registry, digest)
    result["attempt_id"] = attempt.id
    result["verification_record_status"] = registry.status if registry else "not_created"
    audit(
        db,
        user,
        "Verified PAN/GST document",
        "document_verification_attempt",
        attempt.id,
        document_type=kind,
        status=attempt.status,
        registry_status=registry.status if registry else "not_created",
    )
    db.commit()
    return result


@router.get("/verification/records")
def list_verification_records(
    status: Literal["pending_review", "approved", "rejected"] = Query("pending_review"),
    db: Session = Depends(db_session),
    user: User = Depends(current),
):
    _reviewer_only(user)
    records = db.scalars(
        select(VerifiedDocumentRecord)
        .where(VerifiedDocumentRecord.status == status)
        .order_by(VerifiedDocumentRecord.created_at.desc())
        .limit(200)
    ).all()
    return [
        {
            "id": record.id,
            "document_type": record.document_type,
            "status": record.status,
            "source": record.source,
            "fields": decrypt_fields(record.encrypted_fields),
            "provenance": record.provenance,
            "created_at": record.created_at,
            "attempts": [
                {
                    "id": attempt.id,
                    "status": attempt.status,
                    "message": attempt.message,
                    "checks": attempt.checks,
                    "extractor_version": attempt.extractor_version,
                    "ocr_used": attempt.ocr_used,
                    "created_at": attempt.created_at,
                    "fields": decrypt_fields(attempt.encrypted_fields),
                }
                for attempt in db.scalars(
                    select(VerificationAttempt)
                    .where(VerificationAttempt.registry_id == record.id)
                    .order_by(VerificationAttempt.created_at.desc())
                    .limit(20)
                ).all()
            ],
        }
        for record in records
    ]


@router.post("/verification/records/{record_id}/approve")
def approve_verification_record(
    record_id: str,
    decision: RegistryApproval,
    db: Session = Depends(db_session),
    user: User = Depends(current),
):
    _reviewer_only(user)
    record = db.get(VerifiedDocumentRecord, record_id)
    if record is None:
        fail("Verification record not found", 404)
    if record.status != "pending_review":
        fail("Only pending records can be approved", 409)

    identifier_key = "pan_number" if record.document_type == "pan" else "gstin"
    identifier = _identifier(record.document_type, decision.fields)
    if not identifier or identifier_digest(record.document_type, identifier) != record.identifier_digest:
        fail("Approved fields must retain the candidate identifier", 422)

    if record.document_type == "pan":
        name = decision.fields.get("holder_name", "")
        raw_date = decision.fields.get("date_of_birth_or_incorporation", "")
        rules = validate_pan_rules(identifier, name)
        if not name.strip() or not raw_date.strip():
            fail("PAN approval requires holder name and date of birth/incorporation", 422)
        if any(rules.get(key) != "pass" for key in ("pan_shape", "holder_type_code", "serial_range")):
            fail("PAN identifier did not pass structural rules", 422)
        if rules.get("name_initial") != "pass":
            fail("Confirmed PAN holder name must satisfy the PAN surname/name-initial rule", 422)
        normalized_date = _date_key(raw_date)
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", normalized_date):
            fail("PAN approval requires a valid date of birth/incorporation", 422)
        decision.fields["date_of_birth_or_incorporation"] = normalized_date
    else:
        if not decision.fields.get("legal_name", "").strip():
            fail("GST approval requires a confirmed legal name", 422)
        if not decision.fields.get("date_of_liability", "").strip():
            fail("GST approval requires a confirmed registration/liability date", 422)
        if not GSTIN_SHAPE.fullmatch(identifier) or not _gstin_checksum_is_valid(identifier):
            fail("GSTIN did not pass structure and checksum rules", 422)
        submitted_state = decision.fields.get("state_code", identifier[:2]).strip()
        if submitted_state != identifier[:2]:
            fail("GST state code must match the code embedded in the GSTIN", 422)
        decision.fields["state_code"] = identifier[:2]
        normalized_date = _date_key(decision.fields["date_of_liability"])
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", normalized_date):
            fail("GST approval requires a valid liability/registration date", 422)
        decision.fields["date_of_liability"] = normalized_date
        registration_status = decision.fields.get("registration_status", "").strip().casefold()
        if registration_status not in {"active", "inactive"}:
            fail("GST approval requires an independently confirmed active/inactive status", 422)
        decision.fields["registration_status"] = registration_status

    decision.fields[identifier_key] = identifier
    record.encrypted_fields = encrypt_fields(decision.fields)
    record.status = "approved"
    record.source = "manual_review"
    record.provenance = decision.provenance.strip()
    record.approved_by = user.id
    record.approved_at = now()
    audit(
        db,
        user,
        "Approved trusted PAN/GST reference",
        "verified_document_registry",
        record.id,
        document_type=record.document_type,
        source="manual_review",
    )
    db.commit()
    return {"id": record.id, "status": record.status, "message": "Trusted reference approved."}


@router.post("/verification/records/{record_id}/reject")
def reject_verification_record(
    record_id: str,
    decision: RegistryRejection,
    db: Session = Depends(db_session),
    user: User = Depends(current),
):
    _reviewer_only(user)
    record = db.get(VerifiedDocumentRecord, record_id)
    if record is None:
        fail("Verification record not found", 404)
    if record.status != "pending_review":
        fail("Only pending records can be rejected", 409)
    record.status = "rejected"
    record.provenance = f"Rejected during review: {decision.reason.strip()}"
    record.approved_by = user.id
    record.approved_at = now()
    audit(
        db,
        user,
        "Rejected PAN/GST candidate",
        "verified_document_registry",
        record.id,
        document_type=record.document_type,
    )
    db.commit()
    return {"id": record.id, "status": record.status, "message": "Candidate rejected."}


def seed_and_prepare(db: Session) -> None:
    seed_demo_registry(db)
    db.commit()
