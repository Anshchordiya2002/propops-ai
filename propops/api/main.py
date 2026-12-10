"""The API.

Note what is missing: there is no endpoint that sends anything to a tenant. That is
not an oversight. The approval gate is the product — the system drafts and queues, a
person sends. Adding a send endpoint would quietly turn a safe tool into an unsafe one,
so the capability simply does not exist.
"""

from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy.orm import Session

from propops.config import ROOT, get_settings
from propops.db import get_session, init_db
from propops.llm.router import build_provider
from propops.schemas import DecisionIn, EnquiryIn
from propops.services import receptionist

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("propops")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="PropOps AI",
    version="1.0.0",
    lifespan=lifespan,
    description=(
        "AI triage for tenant enquiries with a human approval gate. "
        "Drafts replies; never sends them."
    ),
)
SessionDep = Depends(get_session)


def _as_dict(enquiry: Any) -> dict:
    settings = get_settings()
    return {
        "id": enquiry.id,
        "tenant_name": enquiry.tenant_name,
        "tenant_email": enquiry.tenant_email,
        "property_address": enquiry.property_address,
        "subject": enquiry.subject,
        "body": enquiry.body,
        "status": enquiry.status,
        "category": enquiry.category,
        "urgency": enquiry.urgency,
        "summary": enquiry.summary,
        "confidence": enquiry.confidence,
        "draft_reply": enquiry.draft_reply,
        "final_reply": enquiry.final_reply,
        "guardrail_fired": enquiry.guardrail_fired,
        "needs_review": receptionist.needs_review(enquiry, settings),
        "received_at": enquiry.received_at.isoformat() if enquiry.received_at else None,
        "reviewed_at": enquiry.reviewed_at.isoformat() if enquiry.reviewed_at else None,
    }


@app.get("/health")
def health() -> dict:
    settings = get_settings()
    provider = build_provider(settings)
    return {
        "status": "ok",
        "provider": provider.name,
        "offline_capable": True,
        "prompt_version": settings.prompt_version,
        "confidence_threshold": settings.confidence_threshold,
    }


@app.post("/enquiries", status_code=201)
def create_enquiry(payload: EnquiryIn, session: Session = SessionDep) -> dict:
    enquiry, created = receptionist.ingest(session, payload)
    if created:
        enquiry = receptionist.triage_enquiry(session, enquiry)
    return {"created": created, "enquiry": _as_dict(enquiry)}


@app.get("/enquiries")
def list_enquiries(session: Session = SessionDep) -> list[dict]:
    from propops.models import Enquiry

    rows = session.query(Enquiry).order_by(Enquiry.id).all()
    return [_as_dict(e) for e in rows]


@app.get("/queue")
def review_queue(session: Session = SessionDep) -> list[dict]:
    """Emergencies first, then least confident. The order a human should work in."""
    return [_as_dict(e) for e in receptionist.queue(session)]


@app.get("/enquiries/{enquiry_id}")
def get_enquiry(enquiry_id: int, session: Session = SessionDep) -> dict:
    try:
        enquiry = receptionist.get(session, enquiry_id)
    except receptionist.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    return {
        "enquiry": _as_dict(enquiry),
        "decisions": [
            {
                "action": d.action,
                "reviewer": d.reviewer,
                "note": d.note,
                "original_draft": d.original_draft,
                "final_reply": d.final_reply,
                "created_at": d.created_at.isoformat(),
            }
            for d in receptionist.decisions_for(session, enquiry_id)
        ],
    }


@app.post("/enquiries/{enquiry_id}/decision")
def decide(enquiry_id: int, body: DecisionIn, session: Session = SessionDep) -> dict:
    """Approve, edit or reject. Always attributed — `reviewer` is required."""
    try:
        enquiry = receptionist.get(session, enquiry_id)
        enquiry = receptionist.decide(session, enquiry, body)
    except receptionist.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except receptionist.AlreadyReviewed as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    log.info("enquiry %s %s by %s", enquiry_id, body.action, body.reviewer)
    return _as_dict(enquiry)


@app.post("/triage/preview")
def triage_preview(payload: EnquiryIn) -> dict:
    """Triage without storing anything.

    A pure function: no database write, no audit record, no state. It exists so an
    agent or a person can ask "what would this be classified as?" without creating a
    real enquiry someone then has to clear from the queue.
    """
    from propops.llm import router

    triage, meta = router.triage(payload)
    return {"triage": triage.model_dump(mode="json"), "meta": meta.model_dump(mode="json")}


@app.get("/metrics")
def metrics(session: Session = SessionDep) -> dict:
    from propops.models import Enquiry

    rows = session.query(Enquiry).all()
    by_urgency: dict[str, int] = {}
    by_category: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for e in rows:
        by_urgency[e.urgency or "untriaged"] = by_urgency.get(e.urgency or "untriaged", 0) + 1
        by_category[e.category or "untriaged"] = by_category.get(e.category or "untriaged", 0) + 1
        by_status[e.status] = by_status.get(e.status, 0) + 1
    calls = receptionist.llm_calls(session, 500)
    return {
        "total_enquiries": len(rows),
        "by_urgency": by_urgency,
        "by_category": by_category,
        "by_status": by_status,
        "awaiting_review": len(receptionist.queue(session)),
        "guardrail_escalations": sum(1 for e in rows if e.guardrail_fired),
        "llm_calls": len(calls),
        "llm_failures": sum(1 for c in calls if not c.success),
        "mean_latency_ms": round(sum(c.latency_ms for c in calls) / len(calls), 1) if calls else None,
    }


@app.get("/evaluation")
def evaluation() -> dict:
    path = ROOT / "reports" / "eval.json"
    if not path.exists():
        raise HTTPException(404, "No evaluation yet. Run: python -m propops.evaluate")
    return json.loads(path.read_text())
