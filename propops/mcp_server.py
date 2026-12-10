"""PropOps over MCP: letting an agent drive the system, on a short leash.

Every tool here calls the HTTP API rather than touching the database. That is the
whole design: the rules about what may happen — idempotent ingest, the guardrail, the
requirement that a decision names a reviewer, the absence of any way to send — live in
one place, and an agent gets no privileged back door around them.

Tool scoping is least privilege applied to an agent:

  * **Reads are open.** They change nothing, so there is nothing to protect.
  * **Writes demand a `reviewer`.** An agent acting on someone's behalf has to say
    whose behalf, and that name lands in the same audit trail as a human's. A
    decision whose author cannot be identified is worse than no decision.
  * **There is no send tool, because there is no send endpoint.** The capability does
    not exist anywhere in the system. An agent cannot be prompt-injected into doing
    something the system cannot do.

Run it:    python -m propops.mcp_server
Register:  see "Driving it from Claude Code" in the README.
"""

from __future__ import annotations

from typing import Any

import requests
from mcp.server.fastmcp import FastMCP

from propops.config import get_settings

mcp = FastMCP("propops")
BASE = get_settings().api_url.rstrip("/")
TIMEOUT = 15


def _get(path: str, **params: Any) -> Any:
    response = requests.get(f"{BASE}{path}", params=params or None, timeout=TIMEOUT)
    if response.status_code == 404:
        return {"error": response.json().get("detail", "not found")}
    response.raise_for_status()
    return response.json()


def _post(path: str, payload: dict) -> Any:
    response = requests.post(f"{BASE}{path}", json=payload, timeout=TIMEOUT)
    if response.status_code in (404, 409, 422):
        return {"error": response.json().get("detail", response.text)}
    response.raise_for_status()
    return response.json()


# --------------------------------------------------------------------------- reads
# No side effects, so no attribution required.


@mcp.tool()
def list_queue() -> Any:
    """List enquiries awaiting human review, emergencies first then least confident.

    Read-only. Use this to answer "what needs attention?".
    """
    return _get("/queue")


@mcp.tool()
def get_enquiry(enquiry_id: int) -> Any:
    """Get one enquiry with its triage, draft reply and full decision history.

    Read-only.
    """
    return _get(f"/enquiries/{enquiry_id}")


@mcp.tool()
def list_enquiries() -> Any:
    """List every enquiry with its current status. Read-only."""
    return _get("/enquiries")


@mcp.tool()
def get_metrics() -> Any:
    """Operational counts: by urgency, category and status, plus guardrail escalations,
    how many await review, and LLM call latency and failure counts. Read-only.
    """
    return _get("/metrics")


@mcp.tool()
def get_evaluation() -> Any:
    """The latest evaluation run, including emergency recall — the headline metric.

    Read-only. Returns an error if no evaluation has been run yet.
    """
    result = _get("/evaluation")
    if isinstance(result, dict) and "rows" in result:
        # Drop the per-case detail; an agent wants the headline, not 40 rows.
        return {k: v for k, v in result.items() if k != "rows"}
    return result


@mcp.tool()
def triage_preview(
    subject: str,
    body: str,
    tenant_name: str = "Preview",
    tenant_email: str = "preview@example.com",
    property_address: str = "Not specified",
) -> Any:
    """Triage some text WITHOUT storing it — a dry run.

    Nothing is written: no enquiry, no audit record, no queue entry. Use this to ask
    "how would this be classified?" without creating work for someone to clear.
    """
    return _post(
        "/triage/preview",
        {
            "tenant_name": tenant_name,
            "tenant_email": tenant_email,
            "property_address": property_address,
            "subject": subject,
            "body": body,
        },
    )


# -------------------------------------------------------------------------- writes
# Each one changes state, so each one must name a reviewer. The API rejects a blank
# one; this layer does not try to be clever and supply a default.


@mcp.tool()
def approve_enquiry(enquiry_id: int, reviewer: str, note: str | None = None) -> Any:
    """Approve the drafted reply as it stands.

    `reviewer` is required and is recorded in the audit trail. Approving does not send
    anything — it marks the draft as signed off by a named person.
    """
    return _post(
        f"/enquiries/{enquiry_id}/decision",
        {"action": "approved", "reviewer": reviewer, "note": note},
    )


@mcp.tool()
def edit_reply(enquiry_id: int, reviewer: str, final_reply: str, note: str | None = None) -> Any:
    """Replace the drafted reply with a corrected one.

    Both versions are kept: the model's original draft and the human's final text. The
    gap between them is the only honest signal of where the model is weak.
    `reviewer` is required.
    """
    return _post(
        f"/enquiries/{enquiry_id}/decision",
        {"action": "edited", "reviewer": reviewer, "final_reply": final_reply, "note": note},
    )


@mcp.tool()
def reject_enquiry(enquiry_id: int, reviewer: str, note: str) -> Any:
    """Reject the drafted reply. A rejection is recorded as fully as an approval and is
    never silently retried. `reviewer` and `note` are both required.
    """
    return _post(
        f"/enquiries/{enquiry_id}/decision",
        {"action": "rejected", "reviewer": reviewer, "note": note},
    )


# Deliberately absent: send_reply. There is no send endpoint in the API, so there is
# no tool here either. Drafting and sending are separate acts and only one of them is
# automated.


if __name__ == "__main__":
    mcp.run()
