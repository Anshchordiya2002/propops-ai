"""Contracts in motion.

These are the shapes that cross boundaries — into the API, out of a provider, into
the database layer. They are deliberately separate from the SQLAlchemy models in
`models.py`, which are the shapes at rest. Keeping them apart means the wire format
can change without a migration, and the stored row can carry audit columns that no
caller should be able to set.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

Action = Literal["approved", "edited", "rejected"]


class Category(str, Enum):
    repair = "repair"
    rent_payment = "rent_payment"
    viewing = "viewing"
    complaint = "complaint"
    other = "other"


class Urgency(str, Enum):
    emergency = "emergency"
    high = "high"
    normal = "normal"

    @property
    def rank(self) -> int:
        """Higher is more urgent. Used to prove the guardrail only escalates."""
        return {"normal": 0, "high": 1, "emergency": 2}[self.value]


class EnquiryIn(BaseModel):
    tenant_name: str
    tenant_email: str
    property_address: str
    subject: str
    body: str = Field(min_length=5)


class Triage(BaseModel):
    """What a provider concluded about one enquiry."""

    category: Category
    urgency: Urgency
    summary: str
    confidence: float = Field(ge=0.0, le=1.0)
    draft_reply: str


class TriageMeta(BaseModel):
    """How that conclusion was reached. Never shown to a tenant; always logged."""

    provider: str
    prompt_version: str
    latency_ms: int
    fell_back: bool = False
    guardrail_fired: bool = False
    guardrail_reason: str | None = None


class ProviderResult(BaseModel):
    triage: Triage
    raw_response: str


class DecisionIn(BaseModel):
    action: Action
    reviewer: str = Field(min_length=1)
    final_reply: str | None = None
    note: str | None = None
