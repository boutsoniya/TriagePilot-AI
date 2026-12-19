# Deploy TriagePilot on Render (zero-spend demo)

This repository includes a Render Blueprint for two **free-plan** services:

- **triagepilot-api** — FastAPI backend.
- **triagepilot-dashboard** — Streamlit operator review desk.

## Cost and storage: read before applying

The Blueprint sets both services to Render's `free` plan. It does not define a paid database, persistent disk, worker, or other paid resource. No payment method is required to use this configuration, and committing this file does not create or deploy resources.

**This is a disposable demo deployment, not durable hosting.** The API uses SQLite at:

```text
DATABASE_PATH=/tmp/triagepilot-demo.db
```

The free service filesystem is ephemeral. SQLite data may be lost when the service sleeps, restarts, is replaced, or redeploys. Free web services can also sleep after inactivity and take time to wake. Use synthetic demonstration records only. Do not enter real customer data, credentials, or sensitive support conversations. Do not rely on this deployment for persistent reviews, audit history, backups, or production operations.

The API is deliberately limited to one instance. Do not scale it horizontally: the SQLite database is local to one ephemeral instance and is not shared.

If durable storage becomes necessary later, stop and compare genuinely no-cost options first. Do not attach a disk, select a paid plan, create a paid database, or add a payment method without explicit owner approval after showing the exact expected cost.

## Configure secrets in Render

When a user manually applies the Blueprint, Render prompts for these values. Generate fresh values and enter them only in Render's secret/environment settings, never in GitHub.

### `TRIAGEPILOT_API_TOKENS` (API service)

Supply a JSON object mapping long random bearer tokens to tenant-bound identities. Example shape only:

```json
{
  "REPLACE_WITH_LONG_RANDOM_ADMIN_TOKEN": {
    "subject": "admin-1",
    "role": "admin",
    "tenant_id": "demo"
  },
  "REPLACE_WITH_LONG_RANDOM_REVIEWER_TOKEN": {
    "subject": "reviewer-1",
    "role": "reviewer",
    "tenant_id": "demo"
  },
  "REPLACE_WITH_LONG_RANDOM_VIEWER_TOKEN": {
    "subject": "viewer-1",
    "role": "viewer",
    "tenant_id": "demo"
  },
  "REPLACE_WITH_LONG_RANDOM_INTEGRATION_TOKEN": {
    "subject": "n8n-intake",
    "role": "integration",
    "tenant_id": "demo"
  }
}
```

Replace every placeholder with independently generated secrets. Keep the integration token separate from operator tokens. The integration role can create tickets and drafts but cannot access reviewer operations.

### `TRIAGEPILOT_API_URL` (dashboard service)

After the API service is created, set this to its actual HTTPS base URL, for example:

```text
https://triagepilot-api.onrender.com
```

Use the URL shown in the Render Dashboard.

## Deployment sequence — manual and owner-controlled

1. Open Render Dashboard and choose **New → Blueprint**.
2. Connect `boutsoniya/TriagePilot-AI` and select the branch containing `render.yaml`.
3. Inspect the complete preview. Confirm both services say **Free** and that no disk, database, or other paid resource is proposed. If anything is paid or unclear, cancel; do not apply.
4. Supply `TRIAGEPILOT_API_TOKENS` in Render's secret prompt. Never paste secrets into GitHub.
5. Only if the preview is entirely free and you choose to proceed, apply it from your account.
6. Wait for the API to become healthy at `/ready`. This initializes the configured schema and verifies a database query; `/health` is a lightweight process liveness check.
7. Set the dashboard's `TRIAGEPILOT_API_URL` to the API's actual HTTPS URL and redeploy the dashboard using the free service.
8. Open the dashboard, sign in with a demo reviewer/admin token, and test with synthetic data only.

The existing Render Blueprint is currently configured with automatic sync disabled and has no resources. Pushing this configuration to GitHub does not apply it. Do not approve a sync or deployment without first reviewing the proposed changes and confirming that every resource is free.

## API write-rate limiting

The API applies a process-local limit of 300 write requests per 60 seconds, keyed by a SHA-256 fingerprint of the bearer token. Requests without a bearer token are grouped by the ASGI client address. A rejected write returns HTTP 429 with a `Retry-After` header. Read requests and the `/health` and `/ready` probes are not counted.

This is a best-effort guard for the single-instance MVP, not a distributed or edge rate limiter. Counters reset on process restart. When deploying behind a proxy, verify that the ASGI client address is derived only from trusted proxy configuration; the application does not trust arbitrary `X-Forwarded-For` headers.

## Local backups and recovery

The backend includes a consistent SQLite backup command using SQLite's online backup API and an integrity check:

```bash
python -m backend.scripts.backup_database --destination backups/triagepilot-$(date +%Y%m%d-%H%M%S).sqlite3
```

On Windows PowerShell:

```powershell
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
python -m backend.scripts.backup_database --destination "backups/triagepilot-$stamp.sqlite3"
```

These commands are for a database file you can access. They do not provide automatic backup of a remote free Render instance. A local backup stored only on the same machine is not off-site disaster recovery. Keep backups outside the live database directory and restrict access.

## Current limitations

- This configuration is a free, ephemeral demo; database contents may disappear on restart, sleep/replacement, or redeploy.
- The API and dashboard are configured but are not deployed by this repository change.
- n8n remains a separate workflow import/configuration step and has not been live-verified against an instance.
- Gemini is optional; add `GEMINI_API_KEY` only if you intentionally enable Gemini drafting. The deterministic fallback works without it.
- Outbound delivery remains simulated. No customer email or message is sent.
- SQLite on a free ephemeral service is not suitable for real customer data or production persistence.
- The Blueprint has not been applied. Review the live Render preview before any owner-initiated apply.
