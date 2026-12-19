# TriagePilot AI

**From support request to verified resolution.**

TriagePilot is an AI-assisted customer support operations platform. It turns incoming support requests into structured, evidence-backed resolution workflows with policy checks, escalation, and human approval for sensitive actions.

> Project status: **working MVP foundation**. Ticket intake, SQLite persistence, rule-based triage, lexical knowledge retrieval, evidence-grounded extractive drafts, a persisted human-review API, an n8n workflow export, and a Streamlit review desk are implemented. Optional Gemini-assisted drafting is now implemented behind a provider adapter, with a deterministic fallback. Vector embeddings and production deployment remain planned. Tenant-scoped ticket, review, outbox, metrics, and knowledge retrieval boundaries are implemented in the MVP. Operator API authentication supports admin, reviewer, and read-only viewer roles using environment-configured bearer tokens.

## Why this product?

Support agents repeatedly classify tickets, search internal documentation, interpret policies, draft replies, and decide when to escalate. TriagePilot aims to reduce repetitive handling while keeping decisions traceable and risky actions under human control.

## Current functionality

- FastAPI liveness (`/health`) and database readiness (`/ready`) endpoints.
- Tenant-bound bearer-token identities for admin, reviewer, viewer, and integration roles.
- Validated ticket intake with Pydantic.
- SQLite persistence for accepted tickets with tenant ownership and a legacy-data migration.
- Tenant-scoped ticket retrieval by UUID.
- Explainable rule-based triage and deterministic policy checks.
- Evidence-grounded draft endpoint with source citations and safe abstention.
- Persisted review queue with approve/edit/reject/escalate decisions and reviewer audit fields.
- Review operations metrics API and dashboard snapshot (ticket volume, pending reviews, and reviewer decision mix).
- Append-only, tenant-scoped audit events for ticket intake, knowledge ingestion, review creation/decisions, resolution updates, and simulated delivery; SQLite triggers reject event updates and deletes.
- Explicit ticket resolution tracking, separate from draft approval, with agent note/audit fields and resolution-rate metrics.
- Approved replies enter a persistent, idempotent outbox; delivery is explicitly simulated and never contacts a customer.
- Streamlit operator review desk connected to the FastAPI review API, with bearer-token authentication.
- Role-based authorization for operator endpoints; reviewer audit identity is derived from the verified token.
- Tenant-scoped audit history API (`GET /audit/events`) with bounded pagination and action filtering.
- n8n ticket-intake workflow export (requires import and configuration).
- GitHub Actions CI: Python compilation, backend regression tests, and synthetic draft evaluation.

## MVP workflow

1. **Intake** — receive a ticket through an API/webhook or manual test fixture.
2. **Triage** — identify intent, priority, and ambiguity.
3. **Retrieve** — find relevant knowledge-base passages and retain source metadata.
4. **Draft** — propose a response grounded in retrieved evidence.
5. **Policy check** — flag unsupported claims, policy conflicts, and approval-required actions.
6. **Human review** — approve, edit, reject, or escalate sensitive/uncertain cases.
7. **Record** — store the decision and outcome for audit and evaluation.

TriagePilot is decision support, not an autonomous authority for refunds, account access, or other consequential account changes.

## Initial architecture

- **FastAPI + Python** — API and deterministic business rules.
- **SQLite (current)** — local ticket persistence.
- **n8n (workflow export added)** — starter ticket intake, triage, and draft-routing workflow; instance configuration remains required.
- **Supabase PostgreSQL + pgvector (planned)** — managed persistence and vector retrieval.
- **Gemini (optional, drafting only)** — grounded draft generation through a provider adapter; deterministic fallback works when no key is configured or the provider fails. Triage remains rule-based.
- **Streamlit (implemented)** — lightweight local operator review desk.
- **Evaluation (baseline added)** — synthetic retrieval golden cases and a reproducible evaluation script.

See [PRD](docs/PRD.md), [architecture](docs/ARCHITECTURE.md), [evaluation plan](docs/EVALUATION_PLAN.md), and the [Render deployment guide](docs/DEPLOY_RENDER.md).

## Repository map

```
docs/                 Product requirements, architecture, metrics, decisions
backend/app/          FastAPI application, schemas, and SQLite persistence
backend/tests/        API and domain tests
workflows/            Exported n8n workflow and setup guide
knowledge_base/       Synthetic sample support documents
evaluation/           Synthetic golden cases and evaluation scripts
database/             SQL schema and migrations
dashboard/            Streamlit operator review desk
```

## Local development

Requirements: Python 3.11+.

From the repository root:

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS/Linux
source .venv/bin/activate

pip install -r backend/requirements.txt
uvicorn backend.app.main:app --reload
```

The API creates its SQLite database automatically at `data/triagepilot.db`. To use another path, set `DATABASE_PATH` in your environment.

- Health check: `http://127.0.0.1:8000/health`
- Review and resolution metrics: `http://127.0.0.1:8000/metrics/summary`
- Approved-reply outbox: `http://127.0.0.1:8000/outbox`
- Interactive API docs: `http://127.0.0.1:8000/docs`

Run tests from the repository root:

```bash
python -m pytest backend/tests -q
```

## Knowledge-base retrieval

The MVP includes a deterministic lexical retrieval baseline and three synthetic help-centre documents.

Load the sample documents into the local SQLite database:

```bash
python -m backend.scripts.seed_knowledge
```

By default, sample documents are seeded into the reserved `legacy` tenant. To seed for a configured tenant, set `TRIAGEPILOT_SEED_TENANT_ID` to that tenant's ID before running the script.

Add another approved document:

```bash
curl -X POST http://127.0.0.1:8000/knowledge/documents ^
  -H "Content-Type: application/json" ^
  -d "{\"title\":\"Password reset\",\"source\":\"help-center/password-reset\",\"category\":\"account_access\",\"content\":\"If a reset link expires, request a new link from the official sign-in page.\"}"
```

Search for evidence:

```bash
curl -X POST http://127.0.0.1:8000/knowledge/search ^
  -H "Content-Type: application/json" ^
  -d "{\"query\":\"password reset link expired\",\"limit\":5}"
```

Results include passage text, source metadata, matched terms, and a lexical overlap score. This is a transparent baseline, not semantic similarity; embedding retrieval will be evaluated against it before adoption.

## Triage and policy checks

The current triage endpoint is an explainable, deterministic rules baseline, not an LLM classifier.

```bash
curl -X POST http://127.0.0.1:8000/triage -H "Content-Type: application/json" -d '{"subject":"Cannot sign in","message":"Password reset link expired."}'
```

The policy endpoint flags sensitive actions, security signals, and credential disclosures. Sensitive payment/account actions are blocked from automation and require human review.

```bash
curl -X POST http://127.0.0.1:8000/policy/check -H "Content-Type: application/json" -d '{"subject":"Billing issue","message":"Customer disputes a charge.","proposed_action":"issue refund"}'
```

These rules are conservative and require evaluation against a larger labeled dataset before production use.

## Draft and triage evaluation

Run the labeled synthetic evaluation from the repository root:

```bash
python -m backend.scripts.evaluate_drafts
```

It creates a temporary database, seeds only the synthetic help-centre documents, and reports category/priority accuracy, triage and policy review accuracy, expected-source recall, draft-vs-abstention accuracy, required-fact phrase coverage, and manually defined forbidden-claim matches. If `GEMINI_API_KEY` is set, it also runs the optional Gemini comparison. These phrase-based checks are transparent heuristics, not a semantic hallucination detector. The CI workflow runs the deterministic evaluation on every push and pull request.

## Evidence-grounded drafting

Create a draft from an incoming support question:

```bash
curl -X POST http://127.0.0.1:8000/draft -H "Content-Type: application/json" -d '{"subject":"How can I download my invoice?","message":"I need a copy of my latest subscription invoice."}'
```

The response includes a status, draft text, triage and policy decisions, and citations pointing to the exact retrieved knowledge-base chunks. If no sufficiently relevant evidence is found, the API returns `abstained` with no draft. Sensitive actions, security signals, and possible credential disclosures enter the persisted human-review queue without an automated draft when using the ticket review endpoint.

**Generation modes:** without `GEMINI_API_KEY`, drafting uses the deterministic extractive template. With a configured key, the optional Gemini provider drafts from retrieved passages; the application retains retrieval citations separately. If the provider fails, the deterministic fallback is used. Triage remains rule-based. Model output is still a proposal for human review: it does not send a message, issue refunds, or change accounts.

## Example API request

```bash
curl -X POST http://127.0.0.1:8000/tickets ^
  -H "Content-Type: application/json" ^
  -d "{\"subject\":\"Cannot sign in\",\"message\":\"Password reset did not work.\",\"customer_id\":\"demo-001\",\"channel\":\"web\"}"
```

The response includes a `ticket_id`. Use it with `GET /tickets/{ticket_id}` to retrieve the stored ticket and its resolution state. An agent can record a confirmed outcome with `POST /tickets/{ticket_id}/resolution`; this is separate from approving a draft and requires an agent identifier plus an outcome note.

## Product principles

- Evidence before confidence: responses should cite retrieved sources.
- Human control for sensitive or low-confidence decisions.
- Least privilege: workflows receive only the tools and data they need.
- Traceability: preserve inputs, sources, model/workflow versions, and reviewer decisions.
- Honest evaluation: label synthetic test results as synthetic; never present them as customer outcomes.

## Roadmap

- [x] Define MVP problem, users, workflow, and safety boundaries.
- [x] Establish architecture and evaluation approach.
- [x] Implement ticket intake API and local SQLite persistence.
- [x] Add synthetic knowledge documents and knowledge ingestion API.
- [x] Implement lexical retrieval and evidence-grounded extractive drafting with citations and abstention.
- [x] Add an importable n8n ticket-intake orchestration workflow (requires instance configuration).
- [x] Add deterministic policy checks and a persisted human approval queue with a local Streamlit review desk.
- [x] Add synthetic retrieval and labeled draft/triage evaluation sets with reproducible runners.
- [x] Build local Streamlit operator dashboard and review workflow.
- [x] Add optional Gemini-grounded drafting with deterministic fallback and regression tests.
- [x] Add labeled synthetic draft/triage evaluation with deterministic baseline and optional Gemini comparison (phrase-based heuristic metrics; not semantic factuality).
- [x] Add explicit agent-recorded ticket resolution outcomes and separate resolution metrics.
- [x] Add a persistent outbox for approved replies with idempotent simulated-delivery tracking.
- [ ] Integrate an authenticated outbound provider with retry/idempotency controls and customer-confirmed delivery/resolution events.
- [x] Add bearer-token authentication, operator roles, and tenant-scoped MVP data access.
- [x] Add immutable audit events for key operational actions and a tenant-scoped audit history API.
- [x] Add prompt-free model provider, latency, and fallback telemetry to the audit trail.
- [x] Add a zero-spend Render Blueprint for the FastAPI API and Streamlit dashboard; the free demo uses ephemeral SQLite and is not for real customer data (deployment not yet applied).
- [ ] Migrate from SQLite to managed PostgreSQL before horizontal scaling or production customer workloads.
- [ ] Add production-grade identity provider integration, rate limiting, monitoring, and deployment hardening.

## Configuration and data safety

Copy `.env.example` to `.env` when environment-based integrations are introduced. Never commit API keys, service-role keys, customer data, or real support conversations. The local SQLite database is ignored by Git.

## License

No license has been selected yet. Until one is added, do not assume others have permission to reuse this code.


## Human review queue

Persist a ticket, then create a cited draft for a reviewer:

```bash
curl -X POST http://127.0.0.1:8000/tickets/<ticket_id>/draft
curl http://127.0.0.1:8000/reviews
```

A reviewer records one of four decisions with `POST /reviews/<review_id>/decision`: `approve`, `edit`, `reject`, or `escalate`. The edit decision requires `edited_response`; every decision records the reviewer, optional note, and timestamp. A review item can only be decided once. Approved text is recorded as `final_response`, but **is not sent to the customer**. Sensitive tickets enter the human-review/escalation path without an automated draft.

This review queue uses bearer-token authentication and tenant-scoped access. Outbound messaging remains simulated; configure a dedicated integration token for each tenant's n8n workflow.


## Human review and operator dashboard

Create a review item for an accepted ticket:

```bash
curl -X POST http://127.0.0.1:8000/tickets/<ticket_id>/draft
curl "http://127.0.0.1:8000/reviews?status_filter=pending"
```

The review desk supports approve, edit, reject, and escalate decisions. Sensitive or unsupported tickets can be queued without an automated draft; these cannot be approved as-is. Decisions are stored with reviewer identifier, timestamp, and optional note. Approval records the final response but **does not send it**.

Run the dashboard in a second terminal:

```bash
pip install -r dashboard/requirements.txt
streamlit run dashboard/app.py
```

Set `TRIAGEPILOT_API_URL` if the API is not running at `http://127.0.0.1:8000`. Enter a tenant-bound admin, reviewer, or viewer bearer token in the sidebar. Use HTTPS and managed secrets before any non-local deployment.

## Operator authentication

Configure `TRIAGEPILOT_API_TOKENS` as a JSON object mapping long random bearer tokens to `subject`, `role`, and `tenant_id` values. Roles are `admin`, `reviewer`, `viewer`, and `integration`; integration tokens can create tickets and generate tenant-scoped drafts, but cannot use reviewer operations. Protected endpoints fail closed when the setting is absent or invalid. See [dashboard/README.md](dashboard/README.md) for setup and role permissions. Do not commit real tokens; use HTTPS and network controls before non-local deployment.


## Tenant isolation (MVP)

Every configured API token must include a `tenant_id`. Ticket intake derives tenant ownership from the authenticated admin or integration token; clients cannot choose a tenant in the request body. Ticket reads, review queues and decisions, resolution updates, outbox listing/delivery, metrics, knowledge ingestion/search, and evidence-grounded drafting are scoped to that token's tenant. Existing pre-migration tickets and knowledge documents are assigned to the reserved `legacy` tenant and are not visible to newly configured tenants.

Use a distinct integration token for each tenant's n8n intake workflow. Do not share tokens across organizations. This is an MVP boundary, not a production security certification: deploy behind HTTPS, use a managed secret store, add rate limits and audit monitoring, and review database backup/access controls before handling real customer data.


## Audit trail

The API appends a minimal audit event after key successful operations: ticket creation, knowledge-document ingestion, review creation and decisions, ticket resolution updates, and simulated outbox delivery. Each event records the tenant, verified actor subject, action, resource identifier, outcome, timestamp, and small non-sensitive metadata. Customer messages, ticket subjects, credentials, draft text, and reviewer free-text notes are deliberately excluded.

Read the current tenant's audit history with:

```bash
curl http://127.0.0.1:8000/audit/events?limit=50 \
  -H "Authorization: Bearer <tenant-admin-or-viewer-token>"
```

Filter by action with `?action_filter=review.decided`. Build a resource timeline with `?resource_type=ticket&resource_id=<ticket-uuid>`. Filters can be combined; limits are capped at 200 events per request. The API exposes no update/delete operation, and SQLite triggers reject direct updates or deletes. This is application-level auditability for the MVP, not tamper-proof external compliance storage: production deployments should export events to a separately controlled append-only log service with retention, access monitoring, and backups.


## Workflow execution observability

Every accepted ticket receives a workflow execution ID. The API stores an intake event and exposes a tenant-scoped stage timeline:

- `GET /workflows/{execution_id}` — execution status, current stage, retry count, and stage attempts.
- `POST /workflows/{execution_id}/stages` — integration/admin-only stage updates. Start an attempt, then mark it succeeded or failed with a short error code. A retry is a new attempt; it never overwrites the earlier failure.
- `GET /metrics/workflows` — execution counts by status and failures grouped by stage/error code.

Stage events are append-only in SQLite. The event metadata intentionally excludes ticket content, prompts, drafts, and credentials. The intake stage is recorded automatically; downstream stages are recorded when the workflow orchestrator calls the stage API. This is instrumentation infrastructure, not proof that every n8n stage is already wired or running. Durations are measured by the API between a stage's start and finish events.


## Reliable webhook intake

The ticket API supports an optional `Idempotency-Key` header. For webhook integrations, use the provider's stable event ID so redeliveries return the original ticket and workflow execution rather than creating duplicates:

```bash
curl -X POST http://127.0.0.1:8000/tickets \
  -H "Authorization: Bearer <integration-token>" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: support-provider-event-84721" \
  -d '{"subject":"Cannot sign in","message":"Password reset link expired.","customer_id":"demo-001","channel":"web"}'
```

The same key and payload return the original acceptance. Reusing a key with a different payload returns HTTP 409. Keys are tenant-scoped. In the n8n export, the incoming `x-idempotency-key` header or `body.event_id` is forwarded; the upstream provider must keep that identifier stable across retries. The header remains optional on the API for compatibility, but integrations should treat it as required.
