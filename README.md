# TriagePilot AI

**From support request to verified resolution.**

TriagePilot is an AI-assisted customer support operations platform. It turns incoming support requests into structured, evidence-backed resolution workflows with policy checks, escalation, and human approval for sensitive actions.

> Project status: **Foundation / MVP planning**. This repository currently contains product and technical foundations; integrations and performance claims will be added only after they are implemented and tested.

## Why this product?

Support teams repeatedly classify tickets, search internal documentation, interpret policies, draft replies, and decide when a human must intervene. TriagePilot aims to reduce repetitive handling while keeping decisions traceable and risky actions under human control.

## MVP workflow

1. **Intake** — receive a ticket through an API/webhook or a manual test fixture.
2. **Triage** — identify intent, priority, and whether the request is ambiguous.
3. **Retrieve** — find relevant knowledge-base passages and retain their source metadata.
4. **Draft** — propose a response grounded in retrieved evidence.
5. **Policy check** — flag unsupported claims, policy conflicts, and actions requiring approval.
6. **Human review** — approve, edit, reject, or escalate sensitive/uncertain cases.
7. **Record** — store the decision and outcome for audit and evaluation.

TriagePilot is decision support, not an autonomous authority for refunds, account access, or other consequential account changes.

## Initial architecture

- **n8n** — workflow orchestration, routing, retries, and approval handoffs.
- **Python + FastAPI** — typed API and deterministic business rules.
- **Supabase PostgreSQL + pgvector** — ticket, document, decision, and embedding storage (planned).
- **LLM provider** — model-backed classification and drafting behind a provider boundary (initial provider to be configured).
- **Streamlit** — lightweight operator dashboard (planned).
- **Evaluation** — versioned golden cases and reproducible metrics.

See [PRD](docs/PRD.md), [architecture](docs/ARCHITECTURE.md), and [evaluation plan](docs/EVALUATION_PLAN.md).

## Repository map

```
docs/                 Product requirements, architecture, metrics, decisions
backend/app/          FastAPI application and domain schemas
backend/tests/        API and domain tests
workflows/            Exported n8n workflows (added as they are built)
knowledge_base/       Synthetic sample support documents
evaluation/           Golden cases and evaluation scripts
database/             SQL schema and migrations
frontend/             Operator dashboard (planned)
```

## Local development

Requirements: Python 3.11+.

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r backend/requirements.txt
uvicorn backend.app.main:app --reload
```

Open `http://127.0.0.1:8000/docs` for the API docs and `http://127.0.0.1:8000/health` for the health check.

## Product principles

- Evidence before confidence: responses should cite retrieved sources.
- Human control for sensitive or low-confidence decisions.
- Least privilege: workflows receive only the tools and data they need.
- Traceability: preserve inputs, sources, model/workflow versions, and reviewer decisions.
- Honest evaluation: label synthetic test results as synthetic; never present them as customer outcomes.

## Roadmap

- [x] Define MVP problem, users, workflow, and safety boundaries.
- [x] Establish architecture and evaluation approach.
- [ ] Implement ticket intake API and typed domain model.
- [ ] Add knowledge ingestion and retrieval.
- [ ] Orchestrate triage and drafting in n8n.
- [ ] Add policy checks and human approval.
- [ ] Build golden dataset and evaluation report.
- [ ] Build operator dashboard and deployment.

## Configuration

Copy `.env.example` to `.env` when environment-based integrations are introduced. Never commit API keys, service-role keys, customer data, or real support conversations.

## License

No license has been selected yet. Until one is added, do not assume others have permission to reuse this code.
