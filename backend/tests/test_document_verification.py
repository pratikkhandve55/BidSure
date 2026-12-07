from sqlalchemy import select

from app import document_verification
from app.db import Session
from app.document_verification import _compare, _identifier, _pattern_passed
from app.models import VerificationAttempt, VerifiedDocumentRecord
from app.verification_crypto import decrypt_fields, encrypt_fields, identifier_digest
from test_workflow import P, login, vendor


def test_encrypted_fields_round_trip_and_keyed_identifier():
    fields = {"pan_number": "ABCPM1234D", "holder_name": "SAMPLE MEHTA"}
    encrypted = encrypt_fields(fields)
    assert encrypted != str(fields)
    assert decrypt_fields(encrypted) == fields
    assert identifier_digest("pan", "ab cpm1234d") == identifier_digest("PAN", "ABCPM1234D")


def test_trusted_pan_comparison_matches_and_mismatches():
    trusted = {
        "holder_name": "SAMPLE MEHTA",
        "date_of_birth_or_incorporation": "1990-01-15",
    }
    same = {
        "holder_name": "Sample Mehta",
        "date_of_birth_or_incorporation": "15/01/1990",
    }
    assert _compare("pan", same, trusted)[0] == "verified"
    wrong = {**same, "holder_name": "OTHER PERSON"}
    status, checks = _compare("pan", wrong, trusted)
    assert status == "mismatch"
    assert checks["holder_name_match"] == "mismatch"


def test_missing_trusted_fields_require_resubmission():
    status, checks = _compare(
        "pan",
        {"holder_name": "SAMPLE MEHTA", "date_of_birth_or_incorporation": None},
        {"holder_name": "SAMPLE MEHTA", "date_of_birth_or_incorporation": "1990-01-15"},
    )
    assert status == "needs_resubmission"
    assert checks["date_of_birth_or_incorporation_match"] == "not_checked"


def test_identifier_normalization_is_strict():
    assert _identifier("pan", {"pan_number": " ab cpm1234d "}) == "ABCPM1234D"
    assert _identifier("pan", {"pan_number": "ABCPM1234?"}) is None


def test_no_match_lookup_happens_before_pending_status():
    result = {
        "checks": {
            "pan_shape": "pass",
            "holder_type_code": "pass",
            "serial_range": "pass",
        },
        "fields": {"pan_number": "ABCPM1234D"},
    }
    assert _pattern_passed("pan", result)


def test_upload_pending_repeat_stays_pending_until_staff_approval(client, monkeypatch):
    pan_fields = {
        "pan_number": "ABCPM1234D",
        "holder_name": "SAMPLE MEHTA",
        "date_of_birth_or_incorporation": "1990-01-15",
    }

    def extract(_contents, *, compare_registry=True):
        return {
            "document_type": "PAN",
            "status": "manual_review",
            "ocr_used": False,
            "extractor_version": "test-extractor",
            "name_ocr_conflict": False,
            "fields": dict(pan_fields),
            "message": "Pattern checks passed.",
            "checks": {
                "pan_shape": "pass",
                "holder_type_code": "pass",
                "serial_range": "pass",
                "name_initial": "pass",
                "mock_registry": "not_checked",
            },
            "ocr_diagnostics": {},
        }

    monkeypatch.setattr(document_verification, "process_pan_pdf", extract)
    officer = login(client, "officer")
    supplier = vendor(client)

    def upload(headers):
        return client.post(
            P + "/documents/pan/extract",
            headers=headers,
            files={"file": ("pan.pdf", b"%PDF-1.4 test", "application/pdf")},
        )

    assert upload({}).status_code == 401
    first = upload(supplier)
    assert first.status_code == 200, first.text
    first_result = first.json()
    assert first_result["status"] == "manual_review"
    assert first_result["verification_record_status"] == "pending_review"

    second = upload(supplier)
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "manual_review"

    pending = client.get(P + "/verification/records?status=pending_review", headers=officer)
    assert pending.status_code == 200, pending.text
    assert len(pending.json()) == 1
    record = pending.json()[0]
    assert len(record["attempts"]) == 2
    assert record["fields"]["holder_name"] == "SAMPLE MEHTA"

    with Session() as db:
        stored = db.scalar(
            select(VerifiedDocumentRecord).where(VerifiedDocumentRecord.id == record["id"])
        )
        attempts = db.scalars(
            select(VerificationAttempt).where(VerificationAttempt.registry_id == record["id"])
        ).all()
        assert pan_fields["pan_number"] not in stored.encrypted_fields
        assert len(attempts) == 2
        assert all(pan_fields["holder_name"] not in attempt.encrypted_fields for attempt in attempts)

    vendor_review = client.get(P + "/verification/records?status=pending_review", headers=supplier)
    assert vendor_review.status_code == 403

    approved = client.post(
        P + f"/verification/records/{record['id']}/approve",
        headers=officer,
        json={
            "fields": pan_fields,
            "provenance": "Confirmed with independent authorized test source XYZ-1001",
        },
    )
    assert approved.status_code == 200, approved.text

    matching = upload(supplier)
    assert matching.status_code == 200, matching.text
    assert matching.json()["status"] == "verified"
    assert matching.json()["checks"]["trusted_registry"] == "approved_record_found"

    pan_fields["date_of_birth_or_incorporation"] = "1990-01-16"
    mismatched = upload(supplier)
    assert mismatched.status_code == 200, mismatched.text
    assert mismatched.json()["status"] == "mismatch"
    assert mismatched.json()["checks"]["date_of_birth_or_incorporation_match"] == "mismatch"
