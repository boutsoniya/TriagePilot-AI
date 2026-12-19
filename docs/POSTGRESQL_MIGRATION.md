# PostgreSQL Migration Readiness

**Status:** planning only — the application still runs on SQLite. No PostgreSQL service, credentials, driver, or migration has been provisioned.

## Why a direct connection-string swap will not work

The persistence layer in `backend/app/database.py` is coupled to SQLite in several places:

| Current SQLite dependency | Migration work |
|---|---|
| `sqlite3.Connection`, `sqlite3.Row`, file paths | Introduce a database URL and a PostgreSQL driver; define a shared repository/connection contract. |
| `PRAGMA table_info` schema inspection | Replace startup-time ad hoc alterations with versioned migrations (for example, Alembic). |
| `? ` positional placeholders | Convert SQL to the chosen driver's parameter convention or use a query layer consistently. |
| `BEGIN IMMEDIATE` | Rework idempotency and workflow-stage transactions for PostgreSQL isolation and row-locking semantics. |
| `INSERT OR IGNORE` | Use PostgreSQL `ON CONFLICT DO NOTHING` and verify the intended unique constraint. |
| `rowid` ordering in audit/workflow queries | Add explicit monotonic sequence or timestamp-plus-ID ordering; do not rely on physical row order. |
| SQLite triggers for immutable audit/stage events | Recreate and test immutability with PostgreSQL migrations and restricted DB privileges. |
| SQLite online backup script and persistent disk | Replace with managed PostgreSQL backup/PITR and a tested restore procedure. |

The application currently uses text UUIDs, JSON serialized into text columns, and SQLite-specific transaction behavior. These require explicit schema and compatibility decisions before migration.

## Migration sequence

1. **Freeze the data contract.** Inventory every table, constraint, index, trigger, query, and tenant filter. Define canonical types for UUIDs, timestamps, JSON metadata, and status fields.
2. **Introduce versioned migrations.** Move table creation and legacy-column upgrades out of request-time `initialize_database()`. Add forward-only migration scripts and a clean-database test.
3. **Add a repository boundary.** Keep API/service functions independent of driver objects. Centralize connection lifecycle, transactions, placeholders, and database-specific SQL.
4. **Port concurrency semantics.** Reimplement ticket idempotency and stage-event idempotency using unique constraints and explicit PostgreSQL transactions/locking. Test simultaneous duplicate requests.
5. **Preserve tenant isolation.** Every ticket, review, outbox, knowledge, workflow, and audit query must derive tenant scope from the authenticated principal. Add cross-tenant negative tests for each resource and for writes, not just reads.
6. **Port audit immutability.** Recreate append-only protections and verify application roles cannot update/delete audit or stage events.
7. **Migrate and reconcile data.** Export SQLite consistently, import into PostgreSQL, preserve IDs and timestamps, verify row counts, foreign keys, tenant ownership, and idempotency records.
8. **Cut over safely.** Back up both stores, run a read-only comparison, pause writes for final sync, switch the database URL, run smoke tests, and keep a documented rollback window.
9. **Remove SQLite-only operations.** Replace the SQLite backup command and Render disk assumptions; validate deployment health, restore, and monitoring on PostgreSQL.

## Required acceptance tests

- Fresh database migrations create the complete schema; upgrading a representative legacy SQLite dataset preserves records.
- Concurrent identical ticket intake produces one ticket and one workflow execution; same key with different payload returns conflict.
- Concurrent replay of stage updates does not duplicate events; distinct attempts remain append-only.
- Cross-tenant ticket, review, outbox, knowledge, workflow, metrics, and audit access is denied or returns no resource.
- Audit and workflow event update/delete attempts fail under the application's database role.
- Backup and restore are exercised against the target managed PostgreSQL service.
- CI runs the same API, persistence, idempotency, tenant-isolation, and evaluation suites against PostgreSQL.

## Current boundary

SQLite remains suitable for the single-instance demo configuration documented in [Render deployment](DEPLOY_RENDER.md). Do not enable multiple API instances or treat the current SQLite setup as production multi-tenant storage. This document is a migration plan, not evidence that PostgreSQL support exists.
