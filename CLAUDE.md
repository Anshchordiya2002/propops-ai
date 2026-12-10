# PropOps AI

An AI operations assistant for a property management office: triages tenant enquiries,
drafts replies for a human to approve, and measures itself against a labelled set.

## Stack
Python 3.12 · FastAPI · SQLAlchemy 2 (SQLite) · Pydantic v2 · pytest · MCP SDK

## Hard rules
- The safety guardrail may only RAISE urgency, never lower it.
- Nothing is auto-sent. There is no send endpoint and there must never be one.
- Every state change records a reviewer.
- All tests must pass with no API key set.
- Money and metrics: never float where exactness matters.
- Keep files small and readable.

## Commands
- Tests:   `.venv/bin/pytest -q`
- Ingest:  `.venv/bin/python -m propops.ingest data/enquiries.json`
- API:     `.venv/bin/uvicorn propops.api.main:app --reload`
- Eval:    `.venv/bin/python -m propops.evaluate`
- MCP:     `.venv/bin/python -m propops.mcp_server`
