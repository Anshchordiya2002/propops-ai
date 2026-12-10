"""Provider choice, retry, fallback, and the guardrail.

This is the only place that decides what a triage finally says, and it is where the
system's one non-negotiable rule lives: the deterministic emergency check runs on
every enquiry, whatever the provider concluded, and it may only ever raise urgency.

A false emergency costs a wasted call-out. A missed one can kill somebody. The
asymmetry is the whole reason this file is shaped the way it is.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from propops.config import Settings, get_settings
from propops.llm.base import Provider
from propops.llm.rules import RulesProvider, detect_emergency, draft_reply
from propops.schemas import EnquiryIn, Triage, TriageMeta, Urgency

LogFn = Callable[[str, int, bool, str | None], None]


def build_provider(settings: Settings | None = None) -> Provider:
    """Pick a provider. "auto" quietly prefers offline when there is no key."""
    settings = settings or get_settings()
    choice = settings.llm_provider.lower()
    if choice == "rules" or (choice == "auto" and not settings.llm_api_key):
        return RulesProvider()
    from propops.llm.openai_provider import LLMProvider

    return LLMProvider(settings)


def apply_guardrail(enquiry: EnquiryIn, triage: Triage) -> tuple[Triage, bool, str | None]:
    """Escalate if the rules see an emergency the provider did not.

    Note the direction: this function can raise urgency to emergency, and there is no
    branch anywhere that lowers it. That is deliberate and it is the first thing to
    point at if anyone asks how the system can be trusted.
    """
    is_emergency, reason, advice = detect_emergency(f"{enquiry.subject}\n{enquiry.body}")
    if not is_emergency:
        return triage, False, None
    if triage.urgency is Urgency.emergency:
        # The provider already agreed. Nothing to override, but make sure the reply
        # carries the safety wording, which only the rules know.
        return (
            triage.model_copy(update={"draft_reply": draft_reply(enquiry, triage.category, advice)}),
            False,
            reason,
        )
    escalated = triage.model_copy(
        update={
            "urgency": Urgency.emergency,
            "summary": f"{reason} (escalated by guardrail): {triage.summary}",
            "draft_reply": draft_reply(enquiry, triage.category, advice),
        }
    )
    assert escalated.urgency.rank >= triage.urgency.rank  # the invariant, in code
    return escalated, True, reason


def triage(
    enquiry: EnquiryIn,
    settings: Settings | None = None,
    log: LogFn | None = None,
) -> tuple[Triage, TriageMeta]:
    settings = settings or get_settings()
    provider = build_provider(settings)
    fell_back = False
    started = time.perf_counter()

    try:
        result = provider.triage(enquiry)
    except Exception as first_error:  # noqa: BLE001 - any provider failure is equal here
        elapsed = int((time.perf_counter() - started) * 1000)
        if log:
            log(provider.name, elapsed, False, str(first_error)[:500])
        try:
            result = provider.triage(enquiry)  # one retry: most failures are transient
        except Exception as second_error:  # noqa: BLE001
            elapsed = int((time.perf_counter() - started) * 1000)
            if log:
                log(provider.name, elapsed, False, str(second_error)[:500])
            provider = RulesProvider()
            result = provider.triage(enquiry)
            fell_back = True

    latency_ms = int((time.perf_counter() - started) * 1000)
    if log:
        log(provider.name, latency_ms, True, None)

    final, guardrail_fired, guardrail_reason = apply_guardrail(enquiry, result.triage)
    meta = TriageMeta(
        provider=provider.name,
        prompt_version=settings.prompt_version,
        latency_ms=latency_ms,
        fell_back=fell_back,
        guardrail_fired=guardrail_fired,
        guardrail_reason=guardrail_reason,
    )
    return final, meta
