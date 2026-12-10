"""Shapes at rest.

Two rules drive this schema:

1. The model's output and the trusted record are different things. `TriageResult` is
   append-only — re-running triage adds a row, it never overwrites what a human
   decided. The `Enquiry` carries the current state.
2. Every state change names a person. `Decision.reviewer` is not optional, because
   "who approved this" is the question asked months later, not "was it approved".
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Enquiry(Base):
    __tablename__ = "enquiry"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tenant_name: Mapped[str] = mapped_column(String(120))
    tenant_email: Mapped[str] = mapped_column(String(200))
    property_address: Mapped[str] = mapped_column(String(300))
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)

    # Idempotency: the same message arriving twice is one enquiry, not two.
    content_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    # new -> triaged -> approved | edited | rejected
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)

    category: Mapped[str | None] = mapped_column(String(30), nullable=True)
    urgency: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    summary: Mapped[str | None] = mapped_column(String(400), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    draft_reply: Mapped[str | None] = mapped_column(Text, nullable=True)
    final_reply: Mapped[str | None] = mapped_column(Text, nullable=True)
    guardrail_fired: Mapped[bool] = mapped_column(Boolean, default=False)
    triaged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    triages: Mapped[list["TriageResult"]] = relationship(back_populates="enquiry")
    decisions: Mapped[list["Decision"]] = relationship(back_populates="enquiry")


class TriageResult(Base):
    """Append-only record of every triage attempt, for audit and for re-scoring."""

    __tablename__ = "triage_result"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enquiry_id: Mapped[int] = mapped_column(ForeignKey("enquiry.id"), index=True)
    category: Mapped[str] = mapped_column(String(30))
    urgency: Mapped[str] = mapped_column(String(20))
    summary: Mapped[str] = mapped_column(String(400))
    confidence: Mapped[float] = mapped_column(Float)
    draft_reply: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(50))
    prompt_version: Mapped[str] = mapped_column(String(30))
    fell_back: Mapped[bool] = mapped_column(Boolean, default=False)
    guardrail_fired: Mapped[bool] = mapped_column(Boolean, default=False)
    guardrail_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    raw_response: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    enquiry: Mapped[Enquiry] = relationship(back_populates="triages")


class Decision(Base):
    """One row per human review action. The audit trail."""

    __tablename__ = "decision"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enquiry_id: Mapped[int] = mapped_column(ForeignKey("enquiry.id"), index=True)
    action: Mapped[str] = mapped_column(String(20))
    reviewer: Mapped[str] = mapped_column(String(120))
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Both sides are kept: what the model wrote, and what the human sent. The gap
    # between them is the only honest signal of where the model is weak.
    original_draft: Mapped[str | None] = mapped_column(Text, nullable=True)
    final_reply: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    enquiry: Mapped[Enquiry] = relationship(back_populates="decisions")


class LLMCall(Base):
    """Every provider attempt, successful or not. Cost and reliability evidence."""

    __tablename__ = "llm_call"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enquiry_id: Mapped[int | None] = mapped_column(ForeignKey("enquiry.id"), nullable=True)
    provider: Mapped[str] = mapped_column(String(50))
    prompt_version: Mapped[str] = mapped_column(String(30))
    latency_ms: Mapped[int] = mapped_column(Integer)
    success: Mapped[bool] = mapped_column(Boolean)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
