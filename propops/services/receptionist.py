"""Ingest, triage, and the review decision. The only module that writes state."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from propops.config import Settings, get_settings
from propops.db import content_hash
from propops.llm import router
from propops.models import Decision, Enquiry, LLMCall, TriageResult
from propops.schemas import DecisionIn, EnquiryIn


class NotFound(Exception):
    pass


class AlreadyReviewed(Exception):
    pass


def ingest(session: Session, payload: EnquiryIn) -> tuple[Enquiry, bool]:
    """Store an enquiry. Idempotent on content.

    A tenant chasing their own email, or a forward from a colleague, arrives as the
    same bytes. Hashing the content means a replay cannot create a second enquiry and
    therefore cannot create a second draft reply for someone to send twice.
    """
    digest = content_hash(payload.tenant_email, payload.subject, payload.body)
    existing = session.scalar(select(Enquiry).where(Enquiry.content_hash == digest))
    if existing is not None:
        return existing, False

    enquiry = Enquiry(
        tenant_name=payload.tenant_name,
        tenant_email=payload.tenant_email,
        property_address=payload.property_address,
        subject=payload.subject,
        body=payload.body,
        content_hash=digest,
    )
    session.add(enquiry)
    session.commit()
    session.refresh(enquiry)
    return enquiry, True


def get(session: Session, enquiry_id: int) -> Enquiry:
    enquiry = session.get(Enquiry, enquiry_id)
    if enquiry is None:
        raise NotFound(f"enquiry {enquiry_id} does not exist")
    return enquiry


def triage_enquiry(session: Session, enquiry: Enquiry, settings: Settings | None = None) -> Enquiry:
    """Run triage and record it. Append-only: never destroys a human's correction."""
    settings = settings or get_settings()
    calls: list[LLMCall] = []

    def log(provider: str, latency_ms: int, success: bool, error: str | None) -> None:
        calls.append(
            LLMCall(
                enquiry_id=enquiry.id,
                provider=provider,
                prompt_version=settings.prompt_version,
                latency_ms=latency_ms,
                success=success,
                error=error,
            )
        )

    payload = EnquiryIn(
        tenant_name=enquiry.tenant_name,
        tenant_email=enquiry.tenant_email,
        property_address=enquiry.property_address,
        subject=enquiry.subject,
        body=enquiry.body,
    )
    result, meta = router.triage(payload, settings=settings, log=log)

    session.add(
        TriageResult(
            enquiry_id=enquiry.id,
            category=result.category.value,
            urgency=result.urgency.value,
            summary=result.summary,
            confidence=result.confidence,
            draft_reply=result.draft_reply,
            provider=meta.provider,
            prompt_version=meta.prompt_version,
            fell_back=meta.fell_back,
            guardrail_fired=meta.guardrail_fired,
            guardrail_reason=meta.guardrail_reason,
            raw_response=result.model_dump_json(),
        )
    )
    for call in calls:
        session.add(call)

    # The enquiry carries current state; the TriageResult rows carry the history.
    if enquiry.status in ("new", "triaged"):
        enquiry.category = result.category.value
        enquiry.urgency = result.urgency.value
        enquiry.summary = result.summary
        enquiry.confidence = result.confidence
        enquiry.draft_reply = result.draft_reply
        enquiry.guardrail_fired = meta.guardrail_fired
        enquiry.status = "triaged"
        enquiry.triaged_at = datetime.now(timezone.utc)

    session.commit()
    session.refresh(enquiry)
    return enquiry


def needs_review(enquiry: Enquiry, settings: Settings | None = None) -> bool:
    """Three independent reasons a human must look, any one of which is enough."""
    settings = settings or get_settings()
    if enquiry.status not in ("triaged",):
        return False
    return (
        enquiry.urgency == "emergency"
        or enquiry.guardrail_fired
        or (enquiry.confidence or 0.0) < settings.confidence_threshold
    )


def queue(session: Session, settings: Settings | None = None) -> list[Enquiry]:
    """Emergencies first, then least confident first — the order a human should work."""
    settings = settings or get_settings()
    rows = session.scalars(select(Enquiry).where(Enquiry.status == "triaged")).all()
    pending = [e for e in rows if needs_review(e, settings)]
    rank = {"emergency": 0, "high": 1, "normal": 2}
    return sorted(pending, key=lambda e: (rank.get(e.urgency or "normal", 3), e.confidence or 0.0))


def decide(session: Session, enquiry: Enquiry, payload: DecisionIn) -> Enquiry:
    """Record a human decision. This is the only route to a final reply."""
    if enquiry.status in ("approved", "edited", "rejected"):
        raise AlreadyReviewed(f"enquiry {enquiry.id} was already {enquiry.status}")
    if enquiry.status == "new":
        raise AlreadyReviewed(f"enquiry {enquiry.id} has not been triaged yet")

    final = payload.final_reply if payload.action == "edited" else enquiry.draft_reply
    if payload.action == "edited" and not payload.final_reply:
        raise ValueError("an edit must supply final_reply")
    if payload.action == "rejected":
        final = None

    session.add(
        Decision(
            enquiry_id=enquiry.id,
            action=payload.action,
            reviewer=payload.reviewer,
            note=payload.note,
            original_draft=enquiry.draft_reply,
            final_reply=final,
        )
    )
    enquiry.status = payload.action
    enquiry.final_reply = final
    enquiry.reviewed_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(enquiry)
    return enquiry


def decisions_for(session: Session, enquiry_id: int) -> list[Decision]:
    return list(
        session.scalars(
            select(Decision).where(Decision.enquiry_id == enquiry_id).order_by(Decision.id)
        ).all()
    )


def llm_calls(session: Session, limit: int = 100) -> list[LLMCall]:
    return list(session.scalars(select(LLMCall).order_by(LLMCall.id.desc()).limit(limit)).all())
