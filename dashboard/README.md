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
  "replace-with-admin-token": {"subject": "admin-1", "role": "admin"},
  "replace-with-reviewer-token": {"subject": "agent-1", "role": "reviewer"},
  "replace-with-viewer-token": {"subject": "auditor-1", "role": "viewer"}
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

Ticket intake, ticket lookup, health, triage, policy checks, standalone drafting, and knowledge search remain available without operator authentication for integration/demo use. Put the API behind HTTPS and appropriate network controls before any non-local deployment.

## Delivery

Outbound delivery remains simulated. No email, chat, or customer API provider is contacted.
