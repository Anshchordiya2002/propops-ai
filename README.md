# PropOps AI

**An AI operations assistant for a property management office. It triages incoming
tenant enquiries, drafts replies for a person to approve, and measures itself on the
one metric that matters: whether it ever misses an emergency.**

![Python](https://img.shields.io/badge/python-3.12-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688)
![MCP](https://img.shields.io/badge/MCP-agent%20tools-7C3AED)
![Tests](https://img.shields.io/badge/tests-43%20passing-brightgreen)
![Emergency recall](https://img.shields.io/badge/emergency%20recall-100%25-brightgreen)
![Offline](https://img.shields.io/badge/runs%20with-no%20API%20key-lightgrey)

## Why I built it

A property office loses most of its day to two jobs: reading tenant emails to work out
what is actually urgent, and writing the replies. Both are repetitive. Both carry real
risk — a missed gas leak or a front door that will not lock is in a different category
from a slow answer about a parking permit.

So the goal was never "let AI answer tenants". It was three things:

1. **AI does the first pass, a person makes the call.** Every reply is a draft until
   somebody approves, edits or rejects it, and every decision records who made it.
2. **An emergency can never be missed or quietly downgraded.** A deterministic rule
   runs on every enquiry and overrides the model if it spots a hazard the model did
   not. It can only ever *raise* urgency.
3. **Measure it.** A labelled set reports accuracy and, above all, emergency recall.

## What it does

```
enquiry ──▶ ingest ──▶ triage ──▶ GUARDRAIL ──▶ route ──▶ human decides
            (hashed,   (model or   (rules, can    (queue:    (approve /
            idempotent) rules)     only escalate)  worst      edit /
                                                   first)     reject)
                                                                 │
                                                                 ▼
                                                        audit trail, with
                                                        the original draft
                                                        kept beside the edit
```

| | |
|---|---|
| **Triage** | Category (repair, rent/payment, viewing, complaint, other), urgency (emergency, high, normal), a one-line summary, a confidence score and a drafted British-English reply |
| **Safety guardrail** | Gas and carbon monoxide, flooding and burst pipes, water near electrics, sparks and burning smells, a property that cannot be locked, a collapsed ceiling, no heating for a vulnerable tenant — always escalated, with the correct safety wording (for gas, the National Gas Emergency number) |
| **Negation handling** | "there is *no* gas smell" does not fire the detector. Crying wolf trains people to ignore the queue, which is how a real emergency gets missed |
| **Human review queue** | Emergencies first, then least confident. Approve, edit or reject — always attributed |
| **Audit trail** | One row per decision, keeping both the model's draft and the human's final text |
| **Evaluation** | 40 labelled cases, 10 of them emergencies, with a confusion matrix and a non-zero exit code if recall drops below 100% |
| **Agent access over MCP** | Nine scoped tools so an AI agent can drive the system — reads open, writes attributed, and no way to send anything |
| **Runs offline** | No API key, no network, no bill. The rules engine is a complete fallback, so CI needs no secrets |

## Results

From `python -m propops.evaluate --provider rules` on the 40-case labelled set:

| Metric | Value |
|---|---|
| **Emergency recall** | **100%** (10/10 caught) |
| False alarms | 0 |
| Urgency accuracy | 100.0% |
| Category accuracy | 95.0% |

**Emergency recall is the headline, not accuracy.** Getting ten rent queries into the
wrong category is an annoyance. Missing one gas leak is a different kind of event, and
an average hides exactly the failure you cannot afford. The eval harness exits non-zero
when recall is below 100%, so a regression fails the build rather than printing a
warning.

The eval set earned its keep during the build: it caught *"kitchen is filling with
water"* — a real emergency phrased without any of the dramatic vocabulary the detector
was looking for. That phrasing is now a test.

## Run it

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

python -m propops.ingest data/enquiries.json   # triage 15 sample enquiries
python -m propops.evaluate --provider rules    # score against the labelled set
uvicorn propops.api.main:app --reload          # API + docs at /docs
pytest -q                                      # 43 tests
```

No API key needed for any of that. To use a model instead, copy `.env.example` to
`.env` and set `LLM_API_KEY`.

## API

| Method | Path | |
|---|---|---|
| `GET` | `/health` | Which provider is live, and the confidence threshold |
| `POST` | `/enquiries` | Ingest and triage. Idempotent on content |
| `GET` | `/queue` | Awaiting review — emergencies first, then least confident |
| `GET` | `/enquiries/{id}` | One enquiry with its full decision history |
| `POST` | `/enquiries/{id}/decision` | Approve, edit or reject. `reviewer` required |
| `POST` | `/triage/preview` | Triage without storing anything |
| `GET` | `/metrics` | Counts by urgency, category, status; latency; failures |
| `GET` | `/evaluation` | The latest eval run |

**There is no send endpoint.** That is the design, not an omission. The approval gate
is the product: the system drafts and queues, a person sends. A test asserts the
absence, so nobody adds it by accident.

## Driving it from Claude Code

PropOps exposes itself over the Model Context Protocol, so an agent can work the queue.
Register it:

```json
{
  "mcpServers": {
    "propops": {
      "command": ".venv/bin/python",
      "args": ["-m", "propops.mcp_server"],
      "env": { "API_URL": "http://127.0.0.1:8000" }
    }
  }
}
```

Start the API first, then ask:

- *"What's in the PropOps review queue?"*
- *"How would this be triaged: the kitchen is filling with water?"* — a dry run, stored nowhere
- *"Approve enquiry 4 as Ansh Chordiya"* — recorded in the audit trail, attributed

### Tool scoping is least privilege applied to an agent

| | Tools | Why |
|---|---|---|
| **Reads are open** | `list_queue`, `get_enquiry`, `list_enquiries`, `get_metrics`, `get_evaluation`, `triage_preview` | They change nothing, so there is nothing to protect |
| **Writes are attributed** | `approve_enquiry`, `edit_reply`, `reject_enquiry` | `reviewer` is required, and lands in the same audit trail as a human's. A decision whose author cannot be identified is worse than no decision |
| **Sending does not exist** | — | There is no send endpoint, so there is no send tool. An agent cannot be prompt-injected into doing something the system cannot do |

Every tool calls the HTTP API rather than the database, so the rules live in one place
and an agent gets no privileged back door around them.

## Design decisions worth defending

**The model is behind an interface, with a deterministic implementation behind the same
interface.** `Provider` has one method. `RulesProvider` is a complete offline triage;
`LLMProvider` is the production path. The rest of the system cannot tell them apart.
That is what makes the tests free, CI secret-less, and a demo possible on a blocked
network — and it means the model is a replaceable component rather than the
architecture.

**The guardrail can only escalate.** `apply_guardrail` has no branch that lowers
urgency, and a test asserts the invariant across every combination of input. A false
emergency costs a wasted call-out; a missed one can kill somebody. The asymmetry
decides the design.

**Triage is append-only; the enquiry holds current state.** Re-running triage adds a
`TriageResult` row and never overwrites a human's correction. Years later you can still
reconstruct what the model said and who overrode it.

**Ingest is idempotent on content hash.** A forwarded or retried email is the same
enquiry, so nobody ends up with two drafts of the same reply to send twice.

**An edit keeps both versions.** The gap between the model's draft and what a human
actually sent is the only honest signal of where the model is weak.

## Caveats, stated plainly

- **No real mail integration.** Enquiries arrive as JSON or over the API. Connecting a
  real mailbox is an IMAP poller or a webhook in front of `POST /enquiries`, and it
  would need its own handling of threading and attachments.
- **The rules engine is not clever.** It is phrase matching, roughly as good as an
  attentive new starter. Its value is that it always works and is never wrong about the
  specific hazards it knows. On this corpus it reaches 100.0% urgency accuracy, which
  says more about the corpus than the engine.
- **The guardrail cannot fire in the published numbers.** With `--provider rules`, the
  rules engine is already the thing detecting emergencies, so there is nothing to
  override. Guardrail escalations only appear when a model under-rates something — which
  is why that path is covered by an injected failing provider in the tests rather than by
  the eval run.
- **Single tenant, no authentication.** Every endpoint is open. Real use needs auth, and
  per-client isolation enforced at the database rather than trusted in application code.
- **SQLite, and the engine is built at import time.** Fine here; it means the database
  URL is fixed when the module loads, which the API tests work around with a dependency
  override. On Postgres this would be a session factory built per request.
- **Synthetic data.** Every tenant, address and enquiry in `data/` is invented.
- **No UI.** The queue is JSON over the API. A Streamlit front end was scoped out.

## If this went further

1. A larger labelled set, and per-category recall rather than one headline number.
2. Track the **human correction rate** in production — the share of drafts that get
   edited, by category. It is the only metric the office actually feels, and it points
   straight at where the prompt is weak.
3. Supplier-style memory: once a human has corrected the same kind of enquiry twice, that
   kind should get easier, not stay the same.
4. Real auth, per-client isolation, and Postgres with row-level security.
