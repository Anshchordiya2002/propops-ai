"""Provider selection, fallback, and the one invariant that matters."""

import pytest

from propops.config import Settings
from propops.llm import router
from propops.llm.base import Provider
from propops.llm.rules import RulesProvider
from propops.schemas import Category, EnquiryIn, ProviderResult, Triage, Urgency


class Underrating(Provider):
    """A provider that reads a gas leak and calls it routine. This is the failure the
    guardrail exists for, and the only way to test it is to inject it."""

    name = "underrating"

    def triage(self, enquiry: EnquiryIn) -> ProviderResult:
        return ProviderResult(
            triage=Triage(
                category=Category.repair,
                urgency=Urgency.normal,
                summary="tenant mentions a smell",
                confidence=0.95,
                draft_reply="We will look into it next week.",
            ),
            raw_response="{}",
        )


class Broken(Provider):
    name = "broken"

    def triage(self, enquiry: EnquiryIn) -> ProviderResult:
        raise RuntimeError("upstream 503")


def test_no_key_means_the_offline_engine(settings):
    assert isinstance(router.build_provider(settings), RulesProvider)


def test_guardrail_escalates_when_the_model_underrates_an_emergency(gas_leak):
    triage, fired, reason = router.apply_guardrail(gas_leak, Underrating().triage(gas_leak).triage)
    assert fired
    assert triage.urgency is Urgency.emergency
    assert reason == "suspected gas leak"
    assert "0800 111 999" in triage.draft_reply


def test_guardrail_only_ever_escalates(gas_leak, dripping_tap):
    """The invariant. There is no path through apply_guardrail that lowers urgency."""
    for enquiry in (gas_leak, dripping_tap):
        for urgency in Urgency:
            before = Triage(
                category=Category.repair, urgency=urgency, summary="s",
                confidence=0.9, draft_reply="d",
            )
            after, _, _ = router.apply_guardrail(enquiry, before)
            assert after.urgency.rank >= before.urgency.rank


def test_guardrail_leaves_a_genuine_non_emergency_alone(dripping_tap):
    before = Underrating().triage(dripping_tap).triage
    after, fired, reason = router.apply_guardrail(dripping_tap, before)
    assert not fired and reason is None
    assert after.urgency is before.urgency


def test_provider_failure_falls_back_to_rules(monkeypatch, gas_leak, settings):
    monkeypatch.setattr(router, "build_provider", lambda _s=None: Broken())
    triage, meta = router.triage(gas_leak, settings=settings)
    assert meta.fell_back is True
    assert meta.provider == "rules"
    # Crucially, falling back did not lose the emergency.
    assert triage.urgency is Urgency.emergency


def test_failures_are_logged(monkeypatch, gas_leak, settings):
    monkeypatch.setattr(router, "build_provider", lambda _s=None: Broken())
    entries: list[tuple] = []
    router.triage(gas_leak, settings=settings, log=lambda *a: entries.append(a))
    assert sum(1 for e in entries if e[2] is False) == 2  # two failed attempts
    assert any(e[2] is True for e in entries)             # then a successful fallback


def test_llm_provider_without_a_key_refuses_to_construct():
    from propops.llm.openai_provider import LLMProvider

    with pytest.raises(RuntimeError, match="llm_api_key"):
        LLMProvider(Settings(llm_api_key=None))
