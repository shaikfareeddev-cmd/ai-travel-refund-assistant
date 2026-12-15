"""Core data model for the travel refund assistant.

Every value that comes from a document carries a provenance record
(`FieldEvidence`) so a reviewer can trace it back to the source receipt.
"""
from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:8]}"


class Category(str, Enum):
    transport = "transport"
    accommodation = "accommodation"
    meal = "meal"
    registration = "registration"
    local_transport = "local_transport"
    other = "other"


class FieldEvidence(BaseModel):
    """Where a field value came from and how sure we are."""
    source: str                      # "llm", "rules", "user", "application"
    confidence: float = 1.0          # 0..1
    snippet: Optional[str] = None    # text in the document supporting the value
    note: Optional[str] = None       # e.g. "LLM and rules disagree"


class MealsIncluded(BaseModel):
    breakfast: Optional[bool] = None   # None = unknown -> may trigger a question
    lunch: Optional[bool] = None
    dinner: Optional[bool] = None


class Receipt(BaseModel):
    id: str = Field(default_factory=lambda: new_id("rcp"))
    filename: str
    category: Category = Category.other
    vendor: Optional[str] = None
    doc_date: Optional[date] = None
    # transport / accommodation specifics
    start: Optional[datetime] = None        # departure or check-in
    end: Optional[datetime] = None          # arrival or check-out
    from_location: Optional[str] = None
    to_location: Optional[str] = None
    nights: Optional[int] = None
    distance_km: Optional[float] = None
    amount: Optional[float] = None
    currency: str = "EUR"
    meals_included: MealsIncluded = Field(default_factory=MealsIncluded)
    raw_text: str = ""
    extractor: str = ""
    evidence: dict[str, FieldEvidence] = Field(default_factory=dict)
    verified_by_traveller: bool = False
    excluded: bool = False
    pii_masked: dict[str, int] = Field(default_factory=dict)   # what personal data was masked (counts only)          # traveller said it does not belong to this trip


class TripApplication(BaseModel):
    """Data from the approved travel application (Dienstreiseantrag)."""
    traveller: str
    destination: str
    purpose: str
    planned_start: date
    planned_end: date
    approved_transport: list[str] = Field(default_factory=lambda: ["train"])
    private_extension_declared: bool = False


class EventKind(str, Enum):
    departure = "departure"
    arrival = "arrival"
    stay = "stay"
    business = "business"
    private = "private"
    expense = "expense"


class TimelineEvent(BaseModel):
    id: str = Field(default_factory=lambda: new_id("evt"))
    kind: EventKind
    start: datetime
    end: Optional[datetime] = None
    location: Optional[str] = None
    description: str
    sources: list[str] = Field(default_factory=list)   # receipt ids
    origin: str = "derived"                            # derived | user


class Question(BaseModel):
    id: str = Field(default_factory=lambda: new_id("q"))
    code: str                      # stable identifier of the gap type
    text: str
    kind: str = "choice"           # choice | datetime | text | boolean
    options: list[str] = Field(default_factory=list)
    target: dict[str, Any] = Field(default_factory=dict)  # what the answer updates
    answer: Optional[Any] = None
    reason: str = ""               # why we ask (shown to user for transparency)


class ClaimLine(BaseModel):
    category: str
    description: str
    day: Optional[date] = None
    amount: float
    rule_id: str
    explanation: str
    sources: list[str] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)   # guideline sections (knowledge base)


class Issue(BaseModel):
    severity: str                  # info | warning | blocking
    code: str
    message: str
    sources: list[str] = Field(default_factory=list)


class Claim(BaseModel):
    lines: list[ClaimLine] = Field(default_factory=list)
    issues: list[Issue] = Field(default_factory=list)
    total: float = 0.0
    professional_share: Optional[float] = None   # business days / trip days
    rules_version: str = ""


class TripFacts(BaseModel):
    """Facts the calculation needs. Derived from receipts, confirmed/overridden by the traveller."""
    departure_time: Optional[datetime] = None      # leaving home/office
    return_time: Optional[datetime] = None         # back home/office
    departure_sources: list[str] = Field(default_factory=list)
    return_sources: list[str] = Field(default_factory=list)
    # meals provided free of charge (conference, hosts), per ISO date, beyond hotel breakfast
    meals_provided: dict[str, MealsIncluded] = Field(default_factory=dict)
    private_extension: Optional[bool] = None
    private_days: list[date] = Field(default_factory=list)
    locked: list[str] = Field(default_factory=list)  # fields set by the user; derivation won't overwrite


class CaseStatus(str, Enum):
    draft = "draft"
    submitted = "submitted"
    returned = "returned"        # HR sent back for clarification
    reviewed = "reviewed"        # HR finished checking (NOT an automatic approval)


class AuditEntry(BaseModel):
    at: datetime = Field(default_factory=datetime.now)
    actor: str                   # traveller | hr | system
    action: str
    detail: dict[str, Any] = Field(default_factory=dict)


class Case(BaseModel):
    id: str = Field(default_factory=lambda: new_id("case"))
    owner: str = ""                     # username of the traveller account (access control)
    application: TripApplication
    receipts: list[Receipt] = Field(default_factory=list)
    timeline: list[TimelineEvent] = Field(default_factory=list)
    questions: list[Question] = Field(default_factory=list)
    facts: TripFacts = Field(default_factory=TripFacts)
    claim: Claim = Field(default_factory=Claim)
    status: CaseStatus = CaseStatus.draft
    hr_notes: list[str] = Field(default_factory=list)
    audit: list[AuditEntry] = Field(default_factory=list)

    def log(self, actor: str, action: str, **detail: Any) -> None:
        self.audit.append(AuditEntry(actor=actor, action=action, detail=detail))

    def receipt(self, rid: str) -> Receipt:
        for r in self.receipts:
            if r.id == rid:
                return r
        raise KeyError(rid)
