# TriagePilot Review Desk

A Streamlit operator console for the FastAPI review queue, using API bearer-token authentication.

## Run locally

Start the backend from the repository root:

```bash
pip install -r backend/requirements.txt
uvicorn backend.app.main:app --reload
```

Configure `TRIAGEPILOT_API_TOKENS` in the backend environment as a JSON object mapping long, random bearer tokens to identities and roles:

```json
{
  "replace-with-admin-token": {"subject": "admin-1", "role": "admin", "tenant_id": "demo"},
  "replace-with-reviewer-token": {"subject": "agent-1", "role": "reviewer", "tenant_id": "demo"},
  "replace-with-viewer-token": {"subject": "auditor-1", "role": "viewer", "tenant_id": "demo"}
}
```

Never commit real tokens. If the setting is absent or invalid, protected endpoints fail closed.

In a second terminal:

```bash
pip install -r dashboard/requirements.txt
# Windows PowerShell
$env:TRIAGEPILOT_API_URL="http://127.0.0.1:8000"
streamlit run dashboard/app.py
```

Enter the appropriate token in the dashboard sidebar. The API verifies the operator identity; reviewer, resolver, and delivery audit fields are populated from that identity rather than trusted from the browser.

## Roles

- `admin`: knowledge document ingestion and all operator actions.
- `reviewer`: create drafts for review, make review decisions, record resolution, and record simulated delivery.
- `viewer`: read review queues, metrics, and outbox only.

Ticket intake, ticket lookup, health, readiness, triage, policy checks, standalone drafting, and knowledge search remain available without operator authentication for integration/demo use. The dashboard connection check calls /ready, which verifies database access as well as API availability. Put the API behind HTTPS and appropriate network controls before any non-local deployment.

## Delivery

Outbound delivery remains simulated. No email, chat, or customer API provider is contacted.


## Tenant setup

Every configured bearer token must have a `tenant_id` in addition to `subject` and `role`. Example:

```json
{
  "alpha-admin": {"subject": "admin-1", "role": "admin", "tenant_id": "tenant-alpha"},
  "alpha-reviewer": {"subject": "agent-1", "role": "reviewer", "tenant_id": "tenant-alpha"},
  "alpha-viewer": {"subject": "auditor-1", "role": "viewer", "tenant_id": "tenant-alpha"},
  "alpha-integration": {"subject": "n8n-intake", "role": "integration", "tenant_id": "tenant-alpha"}
}
```

The `integration` role can create tickets for its assigned tenant but cannot read the operator review queue. Use a separate integration token for each tenant's n8n workflow. Existing pre-migration records are assigned to the reserved `legacy` tenant. Never commit real tokens.

Tenant scoping is an MVP isolation layer, not a production security certification. Use HTTPS, managed secrets, rate limits, monitoring, and infrastructure/database access controls before handling real customer data.


## Workflow execution monitor

The dashboard includes a workflow monitor. Paste the `workflow_execution_id` returned by `POST /tickets` to inspect the tenant-scoped stage timeline, retries, stage durations, error codes, and aggregate failure metrics. The dashboard uses the same bearer token and role checks as the API; a viewer, reviewer, or admin can inspect executions within their own tenant.
