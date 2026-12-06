from datetime import date, datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field, model_validator, field_validator


class Conditions(BaseModel):
    expiry: bool = False
    threshold: float | None = Field(None, ge=0, allow_inf_nan=False)
    field: str = Field("", max_length=80)
    expected: str = Field("", max_length=220)
    manual: bool = False
    method: Literal["Document evidence", "External registry"] = "Document evidence"
    effective: date | None = None
    sector: str = Field("", max_length=100)
    evidence: str = Field("", max_length=1400)


class RequirementIn(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    category: str = Field(min_length=1, max_length=80)
    description: str = Field("", max_length=2500)
    mandatory: bool = True
    conditions: Conditions = Field(default_factory=Conditions)


class TenderDetails(BaseModel):
    technical: str = Field("", max_length=5000)
    financial: str = Field("", max_length=5000)
    eligibility: str = Field("", max_length=5000)
    local_content: str = Field("", max_length=5000)
    special: str = Field("", max_length=5000)
    instructions: str = Field("", max_length=5000)


class TenderIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field("", max_length=5000)
    organization: str = Field(min_length=2, max_length=180)
    department: str = Field(min_length=2, max_length=120)
    category: str = Field(min_length=2, max_length=120)
    location: str = Field("", max_length=120)
    value: float = Field(0, ge=0, allow_inf_nan=False)
    opens: datetime
    deadline: datetime
    details: TenderDetails = Field(default_factory=TenderDetails)
    requirements: list[RequirementIn] = Field(default_factory=list, max_length=60)

    @field_validator("opens", "deadline")
    @classmethod
    def utc_date(cls, v):
        return v.astimezone(timezone.utc).replace(tzinfo=None) if v.tzinfo else v

    @model_validator(mode="after")
    def dates(self):
        if self.deadline <= self.opens:
            raise ValueError("Deadline must follow the opening date")
        return self


class OrgIn(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    pan: str = Field("", pattern=r"^(?:[A-Z]{5}[0-9]{4}[A-Z])?$")
    gstin: str = Field(
        "", pattern=r"^(?:[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z])?$"
    )
    address: str = Field("", max_length=500)


class StartBid(BaseModel):
    tender_id: str


class BidEdit(BaseModel):
    declaration: OrgIn


class DecisionIn(BaseModel):
    status: Literal[
        "Approved",
        "Rejected",
        "Clarification requested",
        "Additional documents requested",
        "Manual review",
        "On hold",
    ]
    remarks: str = Field(min_length=4, max_length=5000)
    evidence: str = Field("", max_length=2000)


class ReviewIn(BaseModel):
    status: Literal["Compliant", "Non-compliant", "Manual review required"]
    remarks: str = Field(min_length=4, max_length=2500)


class Correction(BaseModel):
    category: str = Field(min_length=1, max_length=80)
    values: dict[str, str] = Field(max_length=25)
    remarks: str = Field(min_length=4, max_length=2500)


class ProfileIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    notifications: bool = True


class UserIn(BaseModel):
    role: Literal["admin", "officer", "vendor"]
    active: bool = True


class ReportIn(BaseModel):
    kind: Literal[
        "Bid compliance",
        "Tender evaluation",
        "Vendor verification",
        "Missing documents",
        "Risk assessment",
        "Supplier comparison",
        "Audit log",
    ]
    scope_id: str = Field("", max_length=64)
    fmt: Literal["pdf", "csv"] = "pdf"
