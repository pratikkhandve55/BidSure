import re
from datetime import date
from sqlalchemy import func, select
from .db import now
from .models import Config, Document, Job, Requirement, Result, Tender
from .utils import audit
from .verification import check_registry

CATEGORIES = {
    "gst": "GST registration",
    "pan": "PAN declaration",
    "udyam": "Udyam / MSME",
    "startup": "Startup India",
    "nsic": "NSIC registration",
    "epfo": "EPFO registration",
    "esic": "ESIC registration",
    "oem": "OEM authorization",
    "turnover": "Annual turnover",
    "itr": "Income tax evidence",
    "local": "Local content",
    "technical": "Technical certificate",
    "bis": "BIS certification",
    "declaration": "Debarment declaration",
    "other": "Other evidence",
}
DEFAULT_WEIGHTS = {
    "Missing document": 35,
    "Expired document": 50,
    "Mismatched information": 50,
    "Invalid document": 45,
    "Non-compliant": 50,
    "Manual review required": 15,
    "Insufficient evidence": 20,
    "Pending verification": 10,
    "Repeated processing failures": 10,
}
FAILURES = {
    "Missing document",
    "Expired document",
    "Mismatched information",
    "Invalid document",
    "Non-compliant",
}
PATTERNS = {
    "pan": r"[A-Z]{5}[0-9]{4}[A-Z]",
    "gst": r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][A-Z0-9]Z[A-Z0-9]",
}


def gstin_checksum_valid(value):
    alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    total, factor = 0, 2
    for character in reversed(value[:14]):
        product = alphabet.index(character) * factor
        total += product // 36 + product % 36
        factor = 1 if factor == 2 else 2
    return value[-1] == alphabet[(36 - total % 36) % 36]


def setting(db, k, default):
    val = db.get(Config, k)
    return val.value if val else default


def inspect_requirement(db, req, doc, bid, tender):
    c = req.conditions
    expected = {"category": req.category, **c}
    evidence = {
        "expected": expected,
        "values": {},
        "rule": req.name,
        "evaluation_date": tender.deadline.date().isoformat(),
    }
    source = "Document evidence and local rules"

    def out(status, reason, provenance=source):
        return status, reason, provenance, evidence

    if not doc:
        return out(
            "Missing document", "No current document was submitted for this category."
        )
    evidence.update(
        document=doc.id, values=doc.fields, classification=doc.classification
    )
    if doc.status in ("Failed", "Cancelled", "Manual review required"):
        return out(
            "Manual review required",
            doc.error or "Document extraction requires inspection.",
        )
    if doc.status != "Completed":
        return out("Pending verification", "Document processing has not completed.")
    if (
        doc.classification.get("category") != req.category
        or doc.classification.get("certainty") == "Uncertain"
    ):
        return out(
            "Insufficient evidence",
            "Document classification does not substantiate the selected category.",
        )
    fields = {k: v["value"] for k, v in doc.fields.items()}
    if c.get("field") and not fields.get(c["field"]):
        return out(
            "Insufficient evidence", "The configured evidence field was not extracted."
        )
    if any(
        f.get("confidence") is not None and f["confidence"] < 0.7
        for f in doc.fields.values()
    ):
        return out(
            "Manual review required",
            "OCR confidence is below 70% for an extracted field.",
        )
    norm = lambda s: " ".join(str(s or "").casefold().split())
    if fields.get("organization") and norm(fields["organization"]) != norm(
        bid.declaration.get("name")
    ):
        return out(
            "Mismatched information",
            "Extracted organization differs from the submitted organization.",
        )
    if req.category in PATTERNS:
        field = "gstin" if req.category == "gst" else "pan"
        value = fields.get(field, "").upper()
        if not value:
            return out("Insufficient evidence", f"No {field.upper()} was extracted.")
        if not re.fullmatch(PATTERNS[req.category], value):
            return out(
                "Invalid document",
                f"{field.upper()} fails the configured format check.",
            )
        if req.category == "gst" and not gstin_checksum_valid(value):
            return out(
                "Invalid document",
                "GSTIN structure is readable, but its checksum does not pass. OCR may have misread a character.",
            )
        if req.category == "pan":
            valid_holder_types = set("PCHABGJLFT")
            if value[3] not in valid_holder_types:
                return out("Invalid document", "PAN holder-type code is not recognized.")
            if value[5:9] == "0000":
                return out("Invalid document", "PAN serial range is not valid.")
            holder = fields.get("organization", "").split()
            if value[3] == "P" and holder and len(holder) > 1:
                if value[4] != re.sub(r"[^A-Z]", "", holder[-1].upper())[:1]:
                    return out("Invalid document", "PAN name initial does not agree with the extracted holder surname; OCR may have misread a character.")
        declared = bid.declaration.get(field, "").upper()
        if not declared:
            return out(
                "Insufficient evidence",
                f"The bidder did not declare a {field.upper()} for comparison.",
            )
        if value != declared:
            return out(
                "Mismatched information",
                f"{field.upper()} differs from the bidder declaration.",
            )
    if req.category == "udyam":
        if not fields.get("registration"):
            return out(
                "Insufficient evidence",
                "The Udyam registration identifier was not extracted.",
            )
        if not re.fullmatch(
            r"UDYAM-[A-Z]{2}-[0-9]{2}-[0-9]{7}", fields["registration"].upper()
        ):
            return out(
                "Invalid document",
                "The submitted registration identifier does not match the Udyam format.",
            )
    if c.get("expiry"):
        try:
            expiry = date.fromisoformat(fields.get("expiry_date", ""))
        except ValueError:
            return out(
                "Insufficient evidence",
                "No usable certificate expiry date was extracted.",
            )
        if expiry < tender.deadline.date():
            return out(
                "Expired document",
                "Certificate expires before the tender submission deadline.",
            )
    if c.get("threshold") is not None:
        val = fields.get(c.get("field") or "turnover")
        try:
            number = float(str(val).replace(",", ""))
        except ValueError:
            return out(
                "Insufficient evidence",
                "The configured numeric field could not be read.",
            )
        if number < float(c["threshold"]):
            return out(
                "Non-compliant", "Extracted value is below the configured minimum."
            )
    if c.get("expected"):
        if norm(fields.get(c.get("field"))) != norm(c["expected"]):
            return out(
                "Mismatched information",
                "Extracted field differs from the configured expected value.",
            )
    if c.get("method") == "External registry":
        identifier = fields.get(
            (
                "gstin"
                if req.category == "gst"
                else "pan" if req.category == "pan" else "registration"
            ),
            "",
        )
        result = check_registry(db, req, doc, bid, identifier)
        evidence["registry"] = {
            "source": result.source,
            "reference": result.reference,
            "timestamp": result.created_at.isoformat(),
            "requested": result.attempted,
            "disposition": result.disposition,
            "log_id": result.id,
        }
        status = {
            "confirmed": "Compliant",
            "mismatch": "Mismatched information",
            "unavailable": "Manual review required",
        }[result.disposition]
        return out(
            status,
            result.explanation,
            (
                "Authorized external source · " + result.source
                if result.disposition != "unavailable"
                else "External source unavailable"
            ),
        )
    if c.get("manual"):
        return out(
            "Manual review required",
            "The tender requires an officer to inspect this evidence.",
        )
    if not fields:
        return out(
            "Insufficient evidence", "The document has no extracted supporting fields."
        )
    return out(
        "Compliant",
        "Submitted evidence satisfies the configured local checks.",
        "Format and consistency only" if req.category in PATTERNS else source,
    )


def evaluate(db, bid, actor=None):
    if bid.status in ("Approved", "Rejected"):
        return
    db.flush()
    tender = db.get(Tender, bid.tender_id)
    docs = {
        d.category: d
        for d in db.scalars(
            select(Document).where(Document.bid_id == bid.id, Document.current == True)
        )
    }
    reqs = db.scalars(
        select(Requirement).where(Requirement.tender_id == tender.id)
    ).all()
    existing = {
        r.requirement_id: r
        for r in db.scalars(select(Result).where(Result.bid_id == bid.id))
    }
    weights = setting(db, "risk_weights", DEFAULT_WEIGHTS)
    score_weights = setting(db, "supplier_weights", {})
    mandatory = []
    optional_total = 0
    optional_pass = 0
    indicators = []
    for req in reqs:
        c = req.conditions
        if (
            c.get("sector") and c["sector"].casefold() != tender.category.casefold()
        ) or (
            c.get("effective") and c["effective"] > tender.deadline.date().isoformat()
        ):
            continue
        doc = docs.get(req.category)
        status, why, source, evidence = inspect_requirement(db, req, doc, bid, tender)
        result = existing.pop(req.id, None)
        if result and result.reviewed_by and result.evidence == evidence:
            status, why, source = result.status, result.explanation, result.source
        else:
            if not result:
                result = Result(bid_id=bid.id, requirement_id=req.id)
                db.add(result)
            result.document_id = doc.id if doc else None
            result.status = status
            result.explanation = why
            result.source = source
            result.evidence = evidence
            result.created_at = now()
            result.reviewed_by = None
            result.remarks = ""
        if req.mandatory:
            mandatory.append(status)
        else:
            weight = score_weights.get(req.category, 1)
            optional_total += weight
            optional_pass += weight if status == "Compliant" else 0
        if status != "Compliant":
            points = (
                weights.get(status, 10)
                if req.mandatory
                else round(weights.get(status, 10) / 3)
            )
            indicators.append(
                {
                    "requirement": req.name,
                    "status": status,
                    "reason": why,
                    "document_id": doc.id if doc else None,
                    "points": points,
                }
            )
    for obsolete in existing.values():
        db.delete(obsolete)
    failures = db.execute(
        select(Job.document_id, func.count(Job.id))
        .where(
            Job.document_id.in_([d.id for d in docs.values()]), Job.state == "Failed"
        )
        .group_by(Job.document_id)
        .having(func.count(Job.id) >= 2)
    )
    for identity, count in failures:
        indicators.append(
            {
                "requirement": "Document processing",
                "status": "Repeated processing failures",
                "reason": f"{count} failed processing attempts for this evidence.",
                "document_id": identity,
                "points": weights.get("Repeated processing failures", 10),
            }
        )
    bid.compliance = (
        "Non-compliant"
        if any(s in FAILURES for s in mandatory)
        else (
            "Manual review"
            if any(s != "Compliant" for s in mandatory) or not mandatory
            else "Compliant"
        )
    )
    bid.indicators = indicators
    bid.risk_score = min(100, sum(i["points"] for i in indicators))
    bid.risk = (
        "Critical"
        if bid.risk_score >= 75
        else "High" if bid.risk_score >= 35 else "Medium" if bid.risk_score else "Low"
    )
    bid.optional_score = (
        round(100 * optional_pass / optional_total, 1) if optional_total else 0
    )
    audit(db, actor, "Evaluated compliance", "bid", bid.id, status=bid.compliance)
    audit(
        db, actor, "Assessed risk", "bid", bid.id, risk=bid.risk, points=bid.risk_score
    )
