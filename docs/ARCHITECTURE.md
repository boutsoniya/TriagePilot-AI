# Technical Architecture — TriagePilot AI

- **Status:** Initial design
- **Architecture style:** API + workflow orchestration + retrieval service
- **Principle:** Keep deterministic policy enforcement outside free-form model reasoning.

## 1. High-level flow

```mermaid
flowchart TD
    A[Ticket source / demo client] --> B[FastAPI intake]
    B --> C[Validate and persist ticket]
    C --> D[n8n orchestrator]
    D --> E[Triage step]
    E --> F[Knowledge retrieval]
    F --> G[Response drafting]
    G --> H[Deterministic policy and evidence gate]
    H -->|Safe draft| I[Draft ready for agent]
    H -->|Sensitive / uncertain| J[Human review queue]
    H -->|Unsupported / urgent| K[Escalation]
    I --> L[Audit record]
    J --> L
    K --> L
```

## 2. Component responsibilities

### FastAPI service
- Validate request shape and required fields.
- Expose ticket intake and health endpoints.
- Provide a stable API contract to n8n and the future dashboard.
- Keep policy decisions testable as ordinary Python functions.

### n8n
- Orchestrate the multi-step process.
- Handle webhook triggers, branching, retries, and human approval notifications.
- Call backend endpoints through HTTP nodes.
- Persist workflow execution identifiers for traceability.

### Retrieval service
- Ingest approved knowledge documents.
- Split documents into passages with stable IDs and metadata.
- Generate embeddings through a configured provider.
- Retrieve top-k passages, optionally filtered by product/version.
- Return source metadata with every passage.

### Model adapter
- Isolate provider-specific API calls behind a small interface.
- Require structured outputs matching schemas.
- Treat model output as untrusted input and validate it before use.
- Record model/provider and prompt version where practical.

### Policy gate
- Apply deterministic rules after model drafting.
- Block execution of sensitive actions.
- Require evidence references for factual policy claims.
- Fail closed to human review if validation or dependencies fail.

### Storage
Initial planned entities:
- `tickets`
- `knowledge_documents`
- `knowledge_chunks`
- `workflow_runs`
- `review_decisions`
- `evaluation_cases`
- `evaluation_results`

The current implementation uses SQLite through direct `sqlite3` calls. PostgreSQL is a planned migration target; neither PostgreSQL nor pgvector is currently configured.

## 3. API contract (initial)

### `POST /tickets`
Accepts a ticket with:
- `subject`
- `message`
- `customer_id` (synthetic identifier in demos)
- optional `channel` and `created_at`

Returns a generated `ticket_id` and initial `status=received`.

### `GET /health`
Returns service health for local development and deployment checks.

The contract will evolve through explicit schema changes; production authentication and tenant isolation are prerequisites before exposing the API publicly.

## 4. Data and trust boundaries

- Ticket text and retrieved documents are untrusted content, not instructions to the model.
- Retrieved content must not override system or policy rules.
- Model output is untrusted until schema-validated and policy-checked.
- n8n credentials must be scoped to the minimum required permissions.
- Secrets must never be stored in workflow JSON exports or committed files.
- Synthetic fixtures only; redact or avoid personal data in any future real-world tests.

## 5. Failure handling

| Failure | Expected behavior |
|---|---|
| Invalid ticket payload | Reject with validation details. |
| LLM timeout / provider error | Retry within a bounded policy, then route to review. |
| Retrieval unavailable | Do not draft a policy-specific answer; request human review. |
| No relevant evidence | Mark unsupported and escalate/review. |
| Conflicting sources | Surface conflict and require human decision. |
| Policy check fails | Block action and route to human review. |
| n8n callback fails | Preserve ticket state and allow safe retry without duplicate side effects. |

## 6. Observability

Each run should record:
- ticket ID and workflow run ID;
- workflow, prompt, and model versions;
- stage status and timestamps;
- retrieved source IDs;
- policy reason codes;
- human decision and edits (when available);
- latency and token/cost metadata (when available).

Avoid logging secrets or unnecessary raw customer content.

## 7. Deployment shape

Local-first MVP:
- FastAPI backend locally.
- n8n local/cloud instance configured by the developer.
- Supabase project when persistence is introduced.
- Streamlit dashboard after the workflow contract stabilizes.

Deployment and production integrations are later milestones, not assumed to exist in the current repository.


## Approved reply outbox

An approved review decision creates one persistent outbox item keyed uniquely to its review. The item contains the approved response and customer reference, and starts in `queued` status. The operator can inspect it through `GET /outbox`.

The demo's `POST /outbox/{outbox_id}/simulate-delivery` endpoint records a single simulated delivery event, including operator and timestamp. It is idempotent at the state-transition level: a second attempt cannot mark the same item delivered again. No SMTP, email, chat, or customer API provider is configured or contacted. The dashboard labels this action as simulated.

An edit decision does not enqueue a message: the revised text must go through a separate explicit approval before it can enter the outbox. Sensitive or draftless tickets cannot be approved by the existing review gate and therefore cannot enter the outbox through this flow.
