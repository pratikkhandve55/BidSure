"""Public response contracts. Storage keys, password hashes and token digests stay private."""

from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


class AccountOut(BaseModel):
    id: str
    org_id: str
    email: str
    name: str
    role: Literal["officer", "vendor", "admin"]
    active: bool
    preferences: dict[str, Any]


class SessionOut(BaseModel):
    user: AccountOut
    access_token: str
    refresh_token: str


class TenderOut(BaseModel):
    id: str
    owner_id: str
    title: str
    description: str
    organization: str
    department: str
    category: str
    location: str
    value: float
    opens: datetime
    deadline: datetime
    status: str
    details: dict[str, str]
    created_at: datetime


class BidOut(BaseModel):
    id: str
    tender_id: str
    org_id: str
    owner_id: str
    status: str
    declaration: dict[str, str]
    compliance: str
    indicators: list[dict[str, Any]]
    risk: str
    risk_score: float
    optional_score: float
    created_at: datetime
    submitted_at: datetime | None
    updated_at: datetime


class DocumentOut(BaseModel):
    id: str
    bid_id: str | None
    tender_id: str
    uploader_id: str
    category: str
    name: str
    mime: str
    size: int
    current: bool
    replaces_id: str | None
    created_at: datetime
    classification: dict[str, Any]
    fields: dict[str, Any]
    source: str
    status: str
    error: str


class FindingOut(BaseModel):
    id: str
    bid_id: str
    requirement_id: str
    document_id: str | None
    status: str
    explanation: str
    source: str
    evidence: dict[str, Any]
    remarks: str
    reviewed_by: str | None
    created_at: datetime


class ReportOut(BaseModel):
    id: str
    owner_id: str
    title: str
    scope_id: str
    fmt: Literal["csv", "pdf"]
    created_at: datetime


class WorkspaceOut(BaseModel):
    mode: str
    user: AccountOut
    organization: dict[str, str]
    metrics: dict[str, int]
    tenders: list[dict[str, Any]]
    bids: list[dict[str, Any]]
    documents: list[dict[str, Any]]
    activity: list[dict[str, Any]]
    reports: list[ReportOut]
    notifications: list[dict[str, Any]]
    series: list[dict[str, Any]]
    distribution: dict[str, int]
    statuses: dict[str, int]
    categories: dict[str, str]
    sources: dict[str, str]
    connected_sources: list[str]
    policy: dict[str, int | bool]
    risk_weights: dict[str, float]
    supplier_weights: dict[str, float]
