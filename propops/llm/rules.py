"""The safety floor.

This module is not a fallback hack. It is the part of the system that is not allowed
to be wrong.

A language model can be confused, talked round, or simply mistaken about a gas leak.
A phrase match cannot. So the rules here run on *every* enquiry regardless of which
provider produced the triage, and they can only ever make an enquiry more urgent.
"""

from __future__ import annotations

import re

from propops.llm.base import Provider
from propops.schemas import Category, EnquiryIn, ProviderResult, Triage, Urgency

GAS_EMERGENCY_NUMBER = "0800 111 999"

# Each entry: (reason, pattern, safety advice appended to the reply)
EMERGENCY_RULES: list[tuple[str, str, str]] = [
    (
        "suspected gas leak",
        r"\b(gas (leak|smell|smells|odour|odor)|smell(s|ing)? (of )?gas|carbon monoxide|co alarm)\b",
        f"Please leave the property now and do not switch anything on or off. "
        f"Ring the National Gas Emergency Service on {GAS_EMERGENCY_NUMBER} immediately.",
    ),
    (
        "flooding or burst pipe",
        # "kitchen is filling with water" was a real miss found by the eval set: a
        # calmly-worded emergency with none of the dramatic vocabulary. Phrasings get
        # added here when the labelled set catches them, never guessed at.
        r"\b(flood(ing|ed)?|burst pipe|pipe has burst|water (is )?pouring|water (is )?rising"
        r"|filling (up )?with water|water coming in|ceiling (is )?leaking badly|mains leak)\b",
        "Please turn off the stopcock if you can reach it safely. We are arranging an "
        "emergency plumber now.",
    ),
    (
        "water near electrics",
        r"\bwater\b.{0,60}?\b(socket|sockets|light fitting|lights?|fuse ?box|consumer unit|electric\w*)\b",
        "Please switch off the electricity at the consumer unit if it is safe to do so, "
        "and do not touch the affected fittings.",
    ),
    (
        "fire or burning smell",
        r"\b(sparks?|sparking|burning smell|smell(s|ing)? (of )?burning|smoke coming|electrical fire)\b",
        "If you can see smoke or flames, leave the property and ring 999. Do not use the "
        "affected circuit.",
    ),
    (
        "property not secure",
        r"\b((front |back )?door (won'?t|will not|doesn'?t|does not) lock|lock (is )?broken|can'?t lock|window (is )?smashed|broken into)\b",
        "We are treating this as urgent. If you feel unsafe, please ring 101, and we will "
        "arrange a locksmith today.",
    ),
    (
        "no heating or hot water for a vulnerable tenant",
        r"\b(no (heating|hot water)|boiler (is )?(dead|broken|not working))\b.{0,120}\b(baby|infant|newborn|elderly|disabled|vulnerable|pregnant|asthma)\b"
        r"|\b(baby|infant|newborn|elderly|disabled|vulnerable|pregnant)\b.{0,120}\b(no (heating|hot water)|boiler (is )?(dead|broken|not working))\b",
        "We are treating this as a priority. We will arrange a heating engineer today and "
        "can provide temporary heaters in the meantime.",
    ),
    (
        "ceiling collapse",
        r"\bceiling\b.{0,40}?\b(collapsed|come down|coming down|falling in|fallen)\b|\bplaster\b.{0,30}?\bcome down\b",
        "Please keep out of the affected room. We are arranging an emergency inspection.",
    ),
]

# "there is no gas smell", "no sign of flooding" — the enquiry mentions the hazard in
# order to rule it out. A naive keyword match fires on these and cries wolf.
NEGATORS = (
    r"(no|not|never|isn'?t|aren'?t|wasn'?t|don'?t|doesn'?t|didn'?t|without|"
    r"no sign of|nothing like|can'?t smell|cannot smell|couldn'?t smell)"
)

# Order matters. A tenant chasing an unanswered repair for the third time is making a
# complaint about service, not reporting a repair, and should be routed as one.
CATEGORY_PATTERNS: list[tuple[Category, str]] = [
    (Category.complaint, r"\b(complain\w*|unacceptable|disgusting|appalling|third time|fourth time|no ?one has|nobody has|ignored|fed up|disappoint\w*|still waiting|did not turn up|didn'?t turn up|no updates)\b"),
    (Category.repair, r"\b(repair|broken|burst|leak\w*|boiler|radiator|heating|hot water|gas|smoke|spark\w*|tap|toilet|shower|damp|mould|window|door|lock|electric\w*|light\w*|fix|flood\w*|ceiling|plaster|fence|extractor|bulb)\b"),
    (Category.rent_payment, r"\b(rent|payment|paid|arrears|standing order|direct debit|invoice|deposit|refund|balance)\b"),
    (Category.viewing, r"\b(viewing|view the|visit|appointment|see the (flat|house|property)|tenancy start|move in)\b"),
]

REPLY_TEMPLATES: dict[Category, str] = {
    Category.repair: (
        "Dear {name},\n\nThank you for letting us know about the issue at {address}. "
        "We have logged this as a repair and will arrange a contractor visit.\n\n"
        "Kind regards,\nProperty Management Team"
    ),
    Category.rent_payment: (
        "Dear {name},\n\nThank you for your message regarding your account for {address}. "
        "We are checking the ledger and will come back to you with a full breakdown.\n\n"
        "Kind regards,\nProperty Management Team"
    ),
    Category.viewing: (
        "Dear {name},\n\nThank you for your interest in {address}. We will confirm the "
        "available viewing times shortly.\n\n"
        "Kind regards,\nProperty Management Team"
    ),
    Category.complaint: (
        "Dear {name},\n\nThank you for your message, and I am sorry this has not been "
        "handled as it should have been. I am looking into what has happened at {address} "
        "and will come back to you personally.\n\n"
        "Kind regards,\nProperty Management Team"
    ),
    Category.other: (
        "Dear {name},\n\nThank you for your message about {address}. We have passed this "
        "to the right person and will come back to you shortly.\n\n"
        "Kind regards,\nProperty Management Team"
    ),
}


def _is_negated(text: str, match: re.Match[str]) -> bool:
    """True if a negator sits in the ~45 characters before the hazard phrase."""
    window = text[max(0, match.start() - 45) : match.start()]
    return re.search(NEGATORS + r"\s*$|" + NEGATORS + r"\s+\w{0,12}\s*$", window, re.I) is not None


def detect_emergency(text: str) -> tuple[bool, str | None, str | None]:
    """Deterministic emergency check.

    Returns (is_emergency, reason, safety_advice). No model involved, so no amount of
    unusual phrasing in an enquiry can talk it out of firing.
    """
    lowered = text.lower()
    for reason, pattern, advice in EMERGENCY_RULES:
        for match in re.finditer(pattern, lowered, re.I):
            if not _is_negated(lowered, match):
                return True, reason, advice
    return False, None, None


def classify(text: str) -> Category:
    lowered = text.lower()
    for category, pattern in CATEGORY_PATTERNS:
        if re.search(pattern, lowered, re.I):
            return category
    return Category.other


def draft_reply(
    enquiry: EnquiryIn,
    category: Category,
    safety_advice: str | None = None,
) -> str:
    """British English reply. Emergencies carry the correct safety instruction."""
    body = REPLY_TEMPLATES[category].format(
        name=enquiry.tenant_name.split()[0] if enquiry.tenant_name else "Tenant",
        address=enquiry.property_address,
    )
    if safety_advice:
        lines = body.split("\n\n")
        lines.insert(1, safety_advice)
        body = "\n\n".join(lines)
    return body


class RulesProvider(Provider):
    """A complete offline triage. Roughly as good as an attentive new starter.

    Its value is not accuracy. Its value is that it always works: no key, no network,
    no bill, and the test suite runs in CI without secrets.
    """

    name = "rules"

    def triage(self, enquiry: EnquiryIn) -> ProviderResult:
        text = f"{enquiry.subject}\n{enquiry.body}"
        is_emergency, reason, advice = detect_emergency(text)
        category = classify(text)

        if is_emergency:
            urgency = Urgency.emergency
        elif category is Category.complaint:
            urgency = Urgency.high
        else:
            urgency = Urgency.normal

        summary = (enquiry.subject.strip() or enquiry.body.strip())[:140]
        if reason:
            summary = f"{reason}: {summary}"

        # An honest heuristic reports how sure it is. A deterministic emergency match
        # is the one thing this engine is genuinely confident about; falling through to
        # "other" means it recognised nothing, and that belongs in front of a human.
        if is_emergency:
            confidence = 0.80
        elif category is Category.other:
            confidence = 0.45
        else:
            confidence = 0.72

        triage = Triage(
            category=category,
            urgency=urgency,
            confidence=confidence,
            summary=summary,
            draft_reply=draft_reply(enquiry, category, advice),
        )
        return ProviderResult(triage=triage, raw_response="rules-engine: no model call")
