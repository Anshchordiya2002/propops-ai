"""Ingest, review routing and the audit trail."""

import pytest

from propops.schemas import DecisionIn
from propops.services import receptionist


def test_ingest_is_idempotent_on_content(session, gas_leak):
    """A forwarded or retried message must not become a second enquiry, or someone
    ends up with two drafts of the same reply to send."""
    first, created_first = receptionist.ingest(session, gas_leak)
    second, created_second = receptionist.ingest(session, gas_leak)
    assert created_first is True
    assert created_second is False
    assert first.id == second.id


def test_emergency_always_needs_review(session, gas_leak, settings):
    enquiry, _ = receptionist.ingest(session, gas_leak)
    enquiry = receptionist.triage_enquiry(session, enquiry, settings)
    assert enquiry.urgency == "emergency"
    assert receptionist.needs_review(enquiry, settings)


def test_queue_puts_emergencies_first(session, gas_leak, dripping_tap, settings):
    for payload in (dripping_tap, gas_leak):
        enquiry, _ = receptionist.ingest(session, payload)
        receptionist.triage_enquiry(session, enquiry, settings)
    queue = receptionist.queue(session, settings)
    assert queue[0].urgency == "emergency"


def test_an_edit_keeps_the_original_draft(session, gas_leak, settings):
    """The gap between the draft and what a human actually sent is the only honest
    signal of where the model is weak, so both sides are kept."""
    enquiry, _ = receptionist.ingest(session, gas_leak)
    enquiry = receptionist.triage_enquiry(session, enquiry, settings)
    original = enquiry.draft_reply
    receptionist.decide(
        session, enquiry,
        DecisionIn(action="edited", reviewer="Ansh", final_reply="My corrected wording."),
    )
    decision = receptionist.decisions_for(session, enquiry.id)[-1]
    assert decision.original_draft == original
    assert decision.final_reply == "My corrected wording."
    assert decision.reviewer == "Ansh"


def test_a_decision_always_names_a_reviewer():
    with pytest.raises(Exception):
        DecisionIn(action="approved", reviewer="")


def test_an_edit_without_a_reply_is_refused(session, gas_leak, settings):
    enquiry, _ = receptionist.ingest(session, gas_leak)
    enquiry = receptionist.triage_enquiry(session, enquiry, settings)
    with pytest.raises(ValueError):
        receptionist.decide(session, enquiry, DecisionIn(action="edited", reviewer="Ansh"))


def test_cannot_review_the_same_enquiry_twice(session, gas_leak, settings):
    enquiry, _ = receptionist.ingest(session, gas_leak)
    enquiry = receptionist.triage_enquiry(session, enquiry, settings)
    receptionist.decide(session, enquiry, DecisionIn(action="approved", reviewer="Ansh"))
    with pytest.raises(receptionist.AlreadyReviewed):
        receptionist.decide(session, enquiry, DecisionIn(action="approved", reviewer="Someone Else"))


def test_rejection_leaves_no_final_reply(session, gas_leak, settings):
    enquiry, _ = receptionist.ingest(session, gas_leak)
    enquiry = receptionist.triage_enquiry(session, enquiry, settings)
    enquiry = receptionist.decide(
        session, enquiry, DecisionIn(action="rejected", reviewer="Ansh", note="wrong tone"),
    )
    assert enquiry.status == "rejected"
    assert enquiry.final_reply is None
    assert receptionist.decisions_for(session, enquiry.id)[-1].note == "wrong tone"


def test_triage_is_append_only(session, gas_leak, settings):
    """Re-running triage adds a record; it never overwrites what a human decided."""
    enquiry, _ = receptionist.ingest(session, gas_leak)
    receptionist.triage_enquiry(session, enquiry, settings)
    receptionist.triage_enquiry(session, enquiry, settings)
    session.refresh(enquiry)
    assert len(enquiry.triages) == 2
