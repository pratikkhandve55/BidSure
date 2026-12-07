from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from .db import Base, key, now


def pk(prefix):
    return Column(String(64), primary_key=True, default=lambda: key(prefix))


def fk(table, optional=False):
    return Column(String(64), ForeignKey(table + ".id"), nullable=optional, index=True)


def txt(default=""):
    return Column(Text, default=default, nullable=False)


def stamp():
    return Column(DateTime, default=now, nullable=False, index=True)


def obj():
    return Column(JSON, nullable=False, default=dict)


class Organization(Base):
    __tablename__ = "organizations"
    id = pk("ORG")
    name = Column(String(180), nullable=False)
    pan = txt()
    gstin = txt()
    address = txt()


class User(Base):
    __tablename__ = "users"
    id = pk("USR")
    org_id = fk("organizations")
    email = Column(String(254), unique=True, nullable=False)
    name = txt()
    role = Column(String(20), nullable=False)
    password_hash = txt()
    active = Column(Boolean, default=True, nullable=False)
    session_version = Column(Integer, default=0, nullable=False)
    preferences = obj()


class Token(Base):
    __tablename__ = "session_tokens"
    id = Column(String(64), primary_key=True)
    user_id = fk("users")
    purpose = Column(String(20), nullable=False)
    expires = Column(DateTime, nullable=False)


class Tender(Base):
    __tablename__ = "tenders"
    id = pk("TND")
    owner_id = fk("users")
    title = txt()
    description = txt()
    department = txt()
    category = txt()
    organization = txt()
    location = txt()
    value = Column(Float, nullable=False, default=0)
    opens = Column(DateTime, nullable=False)
    deadline = Column(DateTime, nullable=False, index=True)
    status = Column(String(24), index=True, default="Draft")
    details = obj()
    created_at = stamp()


class Requirement(Base):
    __tablename__ = "tender_requirements"
    id = pk("REQ")
    tender_id = fk("tenders")
    name = txt()
    description = txt()
    category = Column(String(80), nullable=False)
    mandatory = Column(Boolean, default=True, nullable=False)
    conditions = obj()


class Bid(Base):
    __tablename__ = "bids"
    __table_args__ = (UniqueConstraint("tender_id", "org_id"),)
    id = pk("BID")
    tender_id = fk("tenders")
    org_id = fk("organizations")
    owner_id = fk("users")
    status = Column(String(35), default="Draft", nullable=False, index=True)
    declaration = obj()
    created_at = stamp()
    submitted_at = Column(DateTime, index=True)
    updated_at = Column(DateTime, default=now, onupdate=now, nullable=False)
    compliance = txt("Pending verification")
    risk = txt("Low")
    risk_score = Column(Float, default=0, nullable=False)
    indicators = Column(JSON, default=list, nullable=False)
    optional_score = Column(Float, default=0, nullable=False)


class Document(Base):
    __tablename__ = "documents"
    id = pk("DOC")
    bid_id = fk("bids", True)
    tender_id = fk("tenders")
    uploader_id = fk("users")
    category = Column(String(80), nullable=False)
    name = txt()
    storage_key = Column(String(80), unique=True, nullable=False)
    mime = txt()
    size = Column(Integer, nullable=False)
    current = Column(Boolean, nullable=False, default=True)
    replaces_id = fk("documents", True)
    created_at = stamp()
    classification = obj()
    fields = obj()
    pages = Column(JSON, default=list, nullable=False)
    source = txt()
    status = Column(String(40), nullable=False, default="Queued", index=True)
    error = txt()


class Job(Base):
    __tablename__ = "processing_jobs"
    id = pk("JOB")
    document_id = fk("documents")
    state = txt("Queued")
    created_at = stamp()
    updated_at = Column(DateTime, default=now, onupdate=now)
    error = txt()


class Result(Base):
    __tablename__ = "compliance_results"
    __table_args__ = (UniqueConstraint("bid_id", "requirement_id"),)
    id = pk("CHK")
    bid_id = fk("bids")
    requirement_id = fk("tender_requirements")
    document_id = fk("documents", True)
    status = txt()
    explanation = txt()
    evidence = obj()
    source = txt()
    reviewed_by = fk("users", True)
    remarks = txt()
    created_at = stamp()


class Decision(Base):
    __tablename__ = "decisions"
    id = pk("REV")
    bid_id = fk("bids")
    officer_id = fk("users")
    status = txt()
    remarks = txt()
    evidence = txt()
    created_at = stamp()


class Audit(Base):
    __tablename__ = "audit_logs"
    id = pk("EVT")
    actor_id = fk("users", True)
    action = txt()
    entity = txt()
    entity_id = Column(String(64), index=True)
    details = obj()
    created_at = stamp()


class Notice(Base):
    __tablename__ = "notifications"
    id = pk("MSG")
    user_id = fk("users")
    title = txt()
    message = txt()
    route = txt()
    read = Column(Boolean, default=False, nullable=False)
    created_at = stamp()


class Config(Base):
    __tablename__ = "configuration"
    id = Column(String(100), primary_key=True)
    value = obj()


class Report(Base):
    __tablename__ = "reports"
    id = pk("RPT")
    owner_id = fk("users")
    title = txt()
    scope_id = txt()
    fmt = txt()
    storage_key = txt()
    created_at = stamp()


class RegistryCheck(Base):
    __tablename__ = "external_verification_logs"
    id = pk("EXT")
    bid_id = fk("bids")
    requirement_id = fk("tender_requirements")
    document_id = fk("documents")
    digest = Column(String(64), nullable=False)
    source = txt()
    reference = txt()
    explanation = txt()
    disposition = txt()
    attempted = Column(Boolean, nullable=False)
    created_at = stamp()


class VerifiedDocumentRecord(Base):
    """Trusted reference or unapproved candidate for one PAN/GST identifier."""

    __tablename__ = "verified_document_registry"
    __table_args__ = (
        UniqueConstraint(
            "document_type", "identifier_digest", name="uq_verified_doc_identity"
        ),
    )
    id = pk("VREG")
    document_type = Column(String(8), nullable=False, index=True)
    identifier_digest = Column(String(64), nullable=False)
    status = Column(String(24), nullable=False, default="pending_review", index=True)
    source = Column(String(32), nullable=False)
    encrypted_fields = Column(Text, nullable=False)
    provenance = txt()
    created_by = fk("users", True)
    approved_by = fk("users", True)
    created_at = stamp()
    approved_at = Column(DateTime)


class VerificationAttempt(Base):
    """Append-only record of each PAN/GST PDF extraction attempt."""

    __tablename__ = "document_verification_attempts"
    id = pk("VAT")
    registry_id = fk("verified_document_registry", True)
    uploaded_by = fk("users")
    document_type = Column(String(8), nullable=False, index=True)
    identifier_digest = Column(String(64), index=True)
    encrypted_fields = Column(Text, nullable=False)
    checks = obj()
    status = Column(String(32), nullable=False, index=True)
    message = txt()
    extractor_version = txt()
    ocr_used = Column(Boolean, nullable=False, default=False)
    created_at = stamp()
