# TriagePilot Review Desk

A lightweight Streamlit operator console for the persisted FastAPI review queue.

## Run locally

Start the backend from the repository root:

```bash
pip install -r backend/requirements.txt
uvicorn backend.app.main:app --reload
```

In a second terminal:

```bash
pip install -r dashboard/requirements.txt
# Windows PowerShell
$env:TRIAGEPILOT_API_URL="http://127.0.0.1:8000"
streamlit run dashboard/app.py
```

On macOS/Linux, set `export TRIAGEPILOT_API_URL=http://127.0.0.1:8000` before launching.

## What it supports

- View pending review items.
- Inspect ticket context and retrieved source references.
- Preview the proposed response.
- Record approve, edit, reject, or escalate decisions.
- Capture reviewer identifier and an optional note.

The dashboard talks to the API; it does not access SQLite directly. It does not send outbound messages, issue refunds, or perform account changes.

## Security status

This is a local/demo operator UI. It does not yet implement login, role-based access, CSRF protection, or reviewer identity verification. Do not expose it to the public internet or use it with real customer data until authentication, authorization, transport security, and audit requirements are implemented.
