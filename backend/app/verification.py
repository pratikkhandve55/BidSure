import hashlib
from datetime import timedelta
from sqlalchemy import select
from .db import MODE, now
from .models import RegistryCheck
from .providers import RegistryReply, load_provider
from .utils import audit

provider = load_provider(MODE)


def check_registry(db, req, doc, bid, identifier):
    digest = hashlib.sha256(identifier.encode()).hexdigest()
    available = bool(provider and req.category in provider.categories and identifier)
    last = db.scalar(
        select(RegistryCheck)
        .where(
            RegistryCheck.document_id == doc.id,
            RegistryCheck.requirement_id == req.id,
            RegistryCheck.digest == digest,
            RegistryCheck.attempted == available,
        )
        .order_by(RegistryCheck.created_at.desc())
    )
    if last and (
        not available
        or now() - last.created_at
        < timedelta(minutes=5 if last.disposition == "unavailable" else 60)
    ):
        return last
    reply = RegistryReply(
        "unavailable",
        "External source unavailable",
        "",
        "No authorized adapter is available for this evidence.",
    )
    if available:
        try:
            reply = provider.verify(req.category, identifier)
            if reply.disposition not in ("confirmed", "mismatch", "unavailable") or (
                reply.disposition != "unavailable"
                and (not reply.reference or not reply.source)
            ):
                raise ValueError("Source and reference required")
        except Exception:
            reply = RegistryReply(
                "unavailable",
                "External source unavailable",
                "",
                "The authorized provider could not return a traceable response.",
            )
    result = RegistryCheck(
        bid_id=bid.id,
        requirement_id=req.id,
        document_id=doc.id,
        digest=digest,
        source=reply.source,
        reference=reply.reference,
        explanation=reply.explanation,
        disposition=reply.disposition,
        attempted=available,
    )
    db.add(result)
    db.flush()
    audit(
        db,
        None,
        "Checked external verification source",
        "bid",
        bid.id,
        log=result.id,
        source=result.source,
        attempted=available,
        disposition=result.disposition,
    )
    return result
