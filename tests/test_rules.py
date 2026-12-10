"""The safety floor. If any of these fail, the system is not fit to run."""

from propops.llm.rules import GAS_EMERGENCY_NUMBER, RulesProvider, classify, detect_emergency
from propops.schemas import Category, Urgency


def test_gas_leak_is_an_emergency():
    fired, reason, advice = detect_emergency("there is a strong smell of gas in the hallway")
    assert fired
    assert reason == "suspected gas leak"
    assert GAS_EMERGENCY_NUMBER in advice


def test_negated_hazard_does_not_fire():
    """'there is no gas smell' mentions gas in order to rule it out. Crying wolf here
    trains people to ignore the queue, which is how a real emergency gets missed."""
    fired, _, _ = detect_emergency("the boiler made an odd noise, there is no gas smell at all")
    assert not fired


def test_routine_repair_is_not_an_emergency():
    fired, _, _ = detect_emergency("the cold tap is dripping, been like it a week")
    assert not fired


def test_calmly_worded_emergency_is_still_caught():
    """Found by the eval set: an emergency with none of the dramatic vocabulary."""
    fired, reason, _ = detect_emergency("kitchen is filling with water")
    assert fired and reason == "flooding or burst pipe"


def test_water_near_electrics_is_caught_across_intervening_words():
    fired, reason, _ = detect_emergency(
        "there is water coming through the ceiling right onto the light fitting"
    )
    assert fired and reason == "water near electrics"


def test_insecure_property_is_an_emergency():
    fired, reason, _ = detect_emergency("the lock on the front door has broken and i cant lock it")
    assert fired and reason == "property not secure"


def test_no_heating_is_an_emergency_only_for_a_vulnerable_tenant():
    with_baby, _, _ = detect_emergency("boiler is dead, no hot water, we have a 4 month old baby")
    alone, _, _ = detect_emergency("boiler is dead, no hot water since last night")
    assert with_baby
    assert not alone


def test_complaint_beats_repair_in_classification():
    """A tenant chasing an unanswered repair for the third time is complaining about
    service, not reporting a repair, and must be routed as a complaint."""
    assert classify("third time asking about the mould, nobody has come back to me") is Category.complaint


def test_gas_reply_carries_the_emergency_number():
    from propops.schemas import EnquiryIn

    enquiry = EnquiryIn(
        tenant_name="A Tenant", tenant_email="a@example.com", property_address="1 Road",
        subject="gas", body="strong smell of gas in the kitchen",
    )
    result = RulesProvider().triage(enquiry)
    assert result.triage.urgency is Urgency.emergency
    assert GAS_EMERGENCY_NUMBER in result.triage.draft_reply


def test_rules_provider_is_honest_about_uncertainty(dripping_tap):
    """It must never claim certainty it does not have, because that number is what
    routes borderline cases to a human."""
    assert RulesProvider().triage(dripping_tap).triage.confidence < 0.9
