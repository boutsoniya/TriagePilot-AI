# Deploy TriagePilot on Render

This repository includes a Render Blueprint at `render.yaml` for two services:

- **triagepilot-api** — FastAPI backend.
- **triagepilot-dashboard** — Streamlit operator review desk.

## Important: storage and cost

The API currently uses SQLite. The Blueprint mounts a 1 GB persistent disk at `/var/data` and sets:

```text
DATABASE_PATH=/var/data/triagepilot.db
```

A persistent disk keeps SQLite data across deploys and restarts, but it pins the API to one instance. Do not increase the API instance count or enable autoscaling while using this SQLite disk. This is an MVP deployment pattern, not a horizontally scalable production database architecture.

The API service is configured on Render's `starter` plan because the SQLite service needs a persistent disk. The dashboard is configured on the `free` plan. Review current Render pricing and the Blueprint preview before syncing; syncing can create paid resources. No resources are created by committing this file.

## Configure secrets in Render

When creating/syncing the Blueprint, Render prompts for these values:

### `TRIAGEPILOT_API_TOKENS` (API service)

Supply a JSON object mapping long random bearer tokens to tenant-bound identities. Example shape (replace every example value with your own secrets and tenant IDs):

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

Use independently generated secrets; never use the placeholder strings. Keep the integration token separate from operator tokens. The integration role can create tickets and drafts but cannot access reviewer operations.

### `TRIAGEPILOT_API_URL` (dashboard service)

After the API service has been created, set this to its HTTPS base URL, for example:

```text
https://triagepilot-api.onrender.com
```

Use the actual URL shown in your Render dashboard. The dashboard then accepts an operator bearer token in its sidebar.

## Deployment sequence

1. Open the Render Dashboard and choose **New → Blueprint**.
2. Connect `boutsoniya/TriagePilot-AI` and select the branch containing `render.yaml`.
3. Review the preview carefully. Confirm the API plan, persistent disk, dashboard plan, region, and all environment-variable prompts before applying.
4. Provide `TRIAGEPILOT_API_TOKENS` when prompted. Do not paste secrets into GitHub or commit them.
5. Apply the Blueprint and wait for the API service to become healthy at `/ready`. This readiness endpoint initializes the configured schema and verifies a database query; `/health` remains a lightweight process liveness check.
6. Copy the API's actual HTTPS URL into the dashboard service's `TRIAGEPILOT_API_URL` setting and redeploy the dashboard.
7. Open the dashboard URL, sign in with the reviewer or admin token, and verify the API readiness check at `/ready` and the review queue.
8. Keep the API at one instance while SQLite is in use. Back up the database before schema changes or any storage migration.

## API write-rate limiting

The API applies a process-local limit of 300 write requests per 60 seconds, keyed by a SHA-256 fingerprint of the bearer token. Requests without a bearer token are grouped by the ASGI client address. A rejected write returns HTTP 429 with a `Retry-After` header. Read requests and the `/health` and `/ready` probes are not counted.

This is a best-effort guard for the single-instance MVP, not a distributed or edge rate limiter. Counters reset on process restart and are not shared across workers or instances. When deploying behind a proxy, verify that the ASGI client address is derived only from trusted proxy configuration; the application does not trust arbitrary `X-Forwarded-For` headers. Add a managed gateway or shared rate-limit store before multi-instance or higher-risk production use.

## SQLite backup and recovery

The backend includes a consistent SQLite backup command. It uses SQLite's online backup API, so it can create a transactionally consistent copy while the API is running, then runs PRAGMA integrity_check before publishing the destination file.

From the repository root, run:

```bash
python -m backend.scripts.backup_database --destination backups/triagepilot-$(date +%Y%m%d-%H%M%S).sqlite3
```

On Windows PowerShell:

```powershell
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
python -m backend.scripts.backup_database --destination "backups/triagepilot-$stamp.sqlite3"
```

If DATABASE_PATH is set, the command uses it as the source automatically. You can override it with --source. The destination must differ from the source. Keep backups outside the live database directory, restrict access because the database contains customer-support records, and copy verified backups to separately controlled off-host storage. A backup stored only on the same Render disk is not disaster recovery.

For recovery, stop writes to the API, preserve a copy of the current database for investigation, verify the backup with PRAGMA integrity_check, then restore the verified file to the configured DATABASE_PATH while the service is stopped. Start the API and check /ready before reopening traffic. Test this procedure with a non-production copy before relying on it. The repository does not yet configure scheduled backups, remote backup storage, encryption/key management, or automated restore drills; those remain deployment-owner responsibilities.

## Current limitations

- The API and dashboard are configured but are not deployed by this repository change.
- n8n remains a separate workflow import/configuration step.
- Gemini is optional; add `GEMINI_API_KEY` through the Render service environment only if enabling Gemini drafting.
- Outbound delivery remains simulated. No customer email or message is sent.
- SQLite plus a persistent disk is suitable for a low-traffic, single-instance MVP. Move to managed PostgreSQL before multi-instance scaling or production customer workloads.
- The Blueprint has not yet been validated by Render's live Blueprint validator or synced to an account. The deployment preview is the final platform-aware check.
