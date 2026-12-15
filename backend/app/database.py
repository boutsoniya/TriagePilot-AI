import hashlib
import json
import os
import sqlite3
from pathlib import Path
from uuid import UUID, uuid4

from .schemas import TicketCreate


def database_path() -> Path:
    configured = os.getenv("DATABASE_PATH", "data/triagepilot.db")
    return Path(configured)


def get_connection() -> sqlite3.Connection:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_database() -> None:
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS tickets (
                ticket_id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL DEFAULT 'legacy',
                subject TEXT NOT NULL,
                message TEXT NOT NULL,
                customer_id TEXT NOT NULL,
                channel TEXT NOT NULL,
                status TEXT NOT NULL,
                received_at TEXT NOT NULL,
                resolution_status TEXT NOT NULL DEFAULT 'open',
                resolution_note TEXT,
                resolved_by TEXT,
                resolved_at TEXT
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS review_items (
                review_id TEXT PRIMARY KEY,
                ticket_id TEXT NOT NULL REFERENCES tickets(ticket_id),
                draft TEXT,
                citations_json TEXT NOT NULL,
                review_reason TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                decision TEXT,
                reviewer TEXT,
                final_response TEXT,
                note TEXT,
                decided_at TEXT
            )
            """
        )
        ticket_columns = {row["name"] for row in connection.execute("PRAGMA table_info(tickets)")}
        if "tenant_id" not in ticket_columns:
            connection.execute("ALTER TABLE tickets ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'legacy'")
        for column_name, column_type in (
            ("resolution_status", "TEXT NOT NULL DEFAULT 'open'"),
            ("resolution_note", "TEXT"),
            ("resolved_by", "TEXT"),
            ("resolved_at", "TEXT"),
        ):
            if column_name not in ticket_columns:
                connection.execute(
                    f"ALTER TABLE tickets ADD COLUMN {column_name} {column_type}"
                )
        review_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(review_items)")
        }
        if "review_reason" not in review_columns:
            connection.execute("ALTER TABLE review_items ADD COLUMN review_reason TEXT")

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS outbound_messages (
                outbox_id TEXT PRIMARY KEY,
                review_id TEXT NOT NULL UNIQUE REFERENCES review_items(review_id),
                ticket_id TEXT NOT NULL REFERENCES tickets(ticket_id),
                customer_id TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued',
                delivery_mode TEXT NOT NULL DEFAULT 'simulated',
                created_at TEXT NOT NULL,
                delivered_at TEXT,
                delivered_by TEXT,
                delivery_note TEXT
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS knowledge_documents (
                document_id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL DEFAULT 'legacy',
                title TEXT NOT NULL,
                source TEXT NOT NULL,
                category TEXT NOT NULL
            )
            """
        )
        knowledge_columns = {row["name"] for row in connection.execute("PRAGMA table_info(knowledge_documents)")}
        if "tenant_id" not in knowledge_columns:
            connection.execute("ALTER TABLE knowledge_documents ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'legacy'")

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS workflow_executions (
                execution_id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                ticket_id TEXT NOT NULL UNIQUE REFERENCES tickets(ticket_id),
                status TEXT NOT NULL DEFAULT 'running',
                current_stage TEXT NOT NULL DEFAULT 'intake',
                retry_count INTEGER NOT NULL DEFAULT 0,
                started_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT,
                error_code TEXT
            )
            """
        )
        connection.execute("""
            CREATE TABLE IF NOT EXISTS ticket_idempotency (
                tenant_id TEXT NOT NULL,
                idempotency_key TEXT NOT NULL,
                request_hash TEXT NOT NULL,
                ticket_id TEXT NOT NULL REFERENCES tickets(ticket_id),
                execution_id TEXT NOT NULL REFERENCES workflow_executions(execution_id),
                received_at TEXT NOT NULL,
                PRIMARY KEY (tenant_id, idempotency_key)
            )
        """)
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_workflow_tenant_updated ON workflow_executions(tenant_id, updated_at)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS workflow_stage_events (
                event_id TEXT PRIMARY KEY,
                execution_id TEXT NOT NULL REFERENCES workflow_executions(execution_id),
                tenant_id TEXT NOT NULL,
                stage TEXT NOT NULL,
                status TEXT NOT NULL,
                attempt INTEGER NOT NULL DEFAULT 1,
                started_at TEXT NOT NULL,
                completed_at TEXT,
                duration_ms INTEGER,
                error_code TEXT
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_workflow_events_execution ON workflow_stage_events(tenant_id, execution_id)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS workflow_stage_idempotency (
                tenant_id TEXT NOT NULL,
                execution_id TEXT NOT NULL REFERENCES workflow_executions(execution_id),
                idempotency_key TEXT NOT NULL,
                request_hash TEXT NOT NULL,
                PRIMARY KEY (tenant_id, execution_id, idempotency_key)
            )
            """
        )
        connection.execute(
            """CREATE TRIGGER IF NOT EXISTS workflow_stage_events_no_update
               BEFORE UPDATE ON workflow_stage_events
               BEGIN SELECT RAISE(ABORT, 'workflow stage events are immutable'); END"""
        )
        connection.execute(
            """CREATE TRIGGER IF NOT EXISTS workflow_stage_events_no_delete
               BEFORE DELETE ON workflow_stage_events
               BEGIN SELECT RAISE(ABORT, 'workflow stage events are immutable'); END"""
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_events (
                event_id TEXT PRIMARY KEY,
                tenant_id TEXT NOT NULL,
                actor_subject TEXT NOT NULL,
                action TEXT NOT NULL,
                resource_type TEXT NOT NULL,
                resource_id TEXT NOT NULL,
                outcome TEXT NOT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_audit_tenant_created ON audit_events(tenant_id, created_at)"
        )
        connection.execute(
            """CREATE TRIGGER IF NOT EXISTS audit_events_no_update
               BEFORE UPDATE ON audit_events
               BEGIN SELECT RAISE(ABORT, 'audit events are immutable'); END"""
        )
        connection.execute(
            """CREATE TRIGGER IF NOT EXISTS audit_events_no_delete
               BEFORE DELETE ON audit_events
               BEGIN SELECT RAISE(ABORT, 'audit events are immutable'); END"""
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS knowledge_chunks (
                chunk_id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL REFERENCES knowledge_documents(document_id),
                chunk_index INTEGER NOT NULL,
                content TEXT NOT NULL
            )
            """
        )


def save_ticket(ticket_id: UUID, ticket: TicketCreate, received_at: str, tenant_id: str) -> None:
    initialize_database()
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO tickets (
                ticket_id, tenant_id, subject, message, customer_id, channel, status, received_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(ticket_id),
                tenant_id,
                ticket.subject,
                ticket.message,
                ticket.customer_id,
                ticket.channel.value,
                "received",
                received_at,
            ),
        )



def create_ticket_with_idempotency(ticket_id, execution_id, ticket, tenant_id, idempotency_key, received_at):
    """Atomically persist a ticket and its tenant-scoped idempotency record."""
    initialize_database()
    payload = ticket.model_dump(mode="json")
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            "SELECT request_hash, ticket_id, execution_id, received_at FROM ticket_idempotency WHERE tenant_id=? AND idempotency_key=?",
            (tenant_id, idempotency_key),
        ).fetchone()
        if existing:
            if existing["request_hash"] != digest:
                raise ValueError("Idempotency-Key was already used with a different request")
            return dict(existing), False
        connection.execute(
            """INSERT INTO tickets
               (ticket_id, tenant_id, subject, message, customer_id, channel, status, received_at)
               VALUES (?, ?, ?, ?, ?, ?, 'received', ?)""",
            (str(ticket_id), tenant_id, ticket.subject, ticket.message, ticket.customer_id, ticket.channel.value, received_at),
        )
        connection.execute(
            """INSERT INTO workflow_executions
               (execution_id, tenant_id, ticket_id, status, current_stage, started_at, updated_at)
               VALUES (?, ?, ?, 'running', 'intake', ?, ?)""",
            (str(execution_id), tenant_id, str(ticket_id), received_at, received_at),
        )
        connection.execute(
            """INSERT INTO workflow_stage_events
               (event_id, execution_id, tenant_id, stage, status, attempt, started_at, completed_at, duration_ms)
               VALUES (?, ?, ?, 'intake', 'succeeded', 1, ?, ?, 0)""",
            (str(UUID(int=execution_id.int ^ 1)), str(execution_id), tenant_id, received_at, received_at),
        )
        connection.execute(
            "INSERT INTO ticket_idempotency VALUES (?, ?, ?, ?, ?, ?)",
            (tenant_id, idempotency_key, digest, str(ticket_id), str(execution_id), received_at),
        )
    return {"ticket_id": str(ticket_id), "execution_id": str(execution_id), "received_at": received_at}, True


def find_ticket(ticket_id: UUID, tenant_id: str) -> dict | None:
    initialize_database()
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM tickets WHERE ticket_id = ? AND tenant_id = ?",
            (str(ticket_id), tenant_id),
        ).fetchone()
    return dict(row) if row else None


def create_review_item(review_id: UUID, ticket_id: UUID, draft: str | None, citations_json: str, review_reason: str | None, created_at: str) -> None:
    initialize_database()
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO review_items (review_id, ticket_id, draft, citations_json, review_reason, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'pending', ?)
            """,
            (str(review_id), str(ticket_id), draft or "", citations_json, review_reason, created_at),
        )


def list_review_items(status_filter: str = "pending", tenant_id: str = "legacy") -> list[dict]:
    initialize_database()
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT r.*, t.subject, t.customer_id
            FROM review_items r JOIN tickets t ON t.ticket_id = r.ticket_id
            WHERE r.status = ? AND t.tenant_id = ?
            ORDER BY r.created_at ASC
            """,
            (status_filter, tenant_id),
        ).fetchall()
    return [dict(row) for row in rows]


def find_review_item(review_id: UUID, tenant_id: str = "legacy") -> dict | None:
    initialize_database()
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT r.*, t.subject, t.customer_id
            FROM review_items r JOIN tickets t ON t.ticket_id = r.ticket_id
            WHERE r.review_id = ? AND t.tenant_id = ?
            """,
            (str(review_id), tenant_id),
        ).fetchone()
    return dict(row) if row else None


def decide_review_item(
    review_id: UUID, tenant_id: str, decision: str, reviewer: str,
    final_response: str | None, note: str | None, decided_at: str,
) -> dict | None:
    initialize_database()
    with get_connection() as connection:
        cursor = connection.execute(
            """
            UPDATE review_items
            SET status = ?, decision = ?, reviewer = ?, final_response = ?, note = ?, decided_at = ?
            WHERE review_id = ? AND status = 'pending'
              AND ticket_id IN (SELECT ticket_id FROM tickets WHERE tenant_id = ?)
            """,
            (decision, decision, reviewer, final_response, note, decided_at, str(review_id), tenant_id),
        )
        if cursor.rowcount != 1:
            return None
    return find_review_item(review_id, tenant_id)



def get_review_metrics(tenant_id: str = "legacy") -> dict:
    """Return aggregate ticket and review counts for the demo metrics endpoint."""
    initialize_database()
    with get_connection() as connection:
        ticket_total = connection.execute(
            "SELECT COUNT(*) AS count FROM tickets WHERE tenant_id = ?", (tenant_id,)
        ).fetchone()["count"]
        review_total = connection.execute(
            "SELECT COUNT(*) AS count FROM review_items r JOIN tickets t ON t.ticket_id = r.ticket_id WHERE t.tenant_id = ?", (tenant_id,)
        ).fetchone()["count"]
        rows = connection.execute(
            "SELECT r.status, COUNT(*) AS count FROM review_items r JOIN tickets t ON t.ticket_id = r.ticket_id WHERE t.tenant_id = ? GROUP BY r.status", (tenant_id,)
        ).fetchall()
    by_status = {row["status"]: row["count"] for row in rows}
    resolved_total = 0
    with get_connection() as connection:
        resolved_total = connection.execute(
            "SELECT COUNT(*) AS count FROM tickets WHERE tenant_id = ? AND resolution_status = 'resolved'", (tenant_id,)
        ).fetchone()["count"]
    with get_connection() as connection:
        outbox_rows = connection.execute(
            "SELECT o.status, COUNT(*) AS count FROM outbound_messages o JOIN tickets t ON t.ticket_id = o.ticket_id WHERE t.tenant_id = ? GROUP BY o.status", (tenant_id,)
        ).fetchall()
    outbox_by_status = {row["status"]: row["count"] for row in outbox_rows}
    return {
        "queued_outbound": outbox_by_status.get("queued", 0),
        "simulated_deliveries": outbox_by_status.get("delivered", 0),
        "tickets_total": ticket_total,
        "resolved_tickets": resolved_total,
        "reviews_total": review_total,
        "reviews_by_status": by_status,
    }



def set_ticket_resolution(
    ticket_id: UUID, tenant_id: str, resolved: bool, resolved_by: str, note: str,
    resolved_at: str | None,
) -> dict | None:
    """Record an agent-confirmed outcome separately from review approval."""
    initialize_database()
    with get_connection() as connection:
        cursor = connection.execute(
            """
            UPDATE tickets
            SET resolution_status = ?, resolution_note = ?, resolved_by = ?, resolved_at = ?
            WHERE ticket_id = ? AND tenant_id = ?
            """,
            (
                "resolved" if resolved else "open",
                note,
                resolved_by,
                resolved_at,
                str(ticket_id), tenant_id,
            ),
        )
        if cursor.rowcount != 1:
            return None
        row = connection.execute(
            "SELECT * FROM tickets WHERE ticket_id = ? AND tenant_id = ?", (str(ticket_id), tenant_id)
        ).fetchone()
    return dict(row) if row else None


def create_outbox_item(
    outbox_id: UUID, review_id: UUID, ticket_id: UUID,
    customer_id: str, message: str, created_at: str,
) -> dict:
    """Create one queued outbox item per approved review; never contacts a provider."""
    initialize_database()
    with get_connection() as connection:
        connection.execute(
            """
            INSERT OR IGNORE INTO outbound_messages
            (outbox_id, review_id, ticket_id, customer_id, message, status,
             delivery_mode, created_at)
            VALUES (?, ?, ?, ?, ?, 'queued', 'simulated', ?)
            """,
            (str(outbox_id), str(review_id), str(ticket_id), customer_id, message, created_at),
        )
        row = connection.execute(
            "SELECT * FROM outbound_messages WHERE review_id = ?", (str(review_id),)
        ).fetchone()
    return dict(row)


def list_outbox_items(status_filter: str = "queued", tenant_id: str = "legacy") -> list[dict]:
    initialize_database()
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT o.* FROM outbound_messages o JOIN tickets t ON t.ticket_id = o.ticket_id WHERE o.status = ? AND t.tenant_id = ? ORDER BY o.created_at ASC",
            (status_filter, tenant_id),
        ).fetchall()
    return [dict(row) for row in rows]


def simulate_outbox_delivery(
    outbox_id: UUID, tenant_id: str, delivered_by: str, note: str | None, delivered_at: str,
) -> dict | None:
    """Mark a queued item as delivered in simulation mode only."""
    initialize_database()
    with get_connection() as connection:
        cursor = connection.execute(
            """
            UPDATE outbound_messages
            SET status = 'delivered', delivered_at = ?, delivered_by = ?, delivery_note = ?
            WHERE outbox_id = ? AND status = 'queued' AND delivery_mode = 'simulated'
              AND ticket_id IN (SELECT ticket_id FROM tickets WHERE tenant_id = ?)
            """,
            (delivered_at, delivered_by, note, str(outbox_id), tenant_id),
        )
        if cursor.rowcount != 1:
            return None
        row = connection.execute(
            "SELECT * FROM outbound_messages WHERE outbox_id = ? AND ticket_id IN (SELECT ticket_id FROM tickets WHERE tenant_id = ?)", (str(outbox_id), tenant_id)
        ).fetchone()
    return dict(row) if row else None


def append_audit_event(
    event_id: UUID, tenant_id: str, actor_subject: str, action: str,
    resource_type: str, resource_id: str, outcome: str, metadata_json: str,
    created_at: str,
) -> None:
    """Append a minimal audit record; callers must not include customer content or secrets."""
    initialize_database()
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO audit_events
            (event_id, tenant_id, actor_subject, action, resource_type, resource_id,
             outcome, metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (str(event_id), tenant_id, actor_subject, action, resource_type,
             resource_id, outcome, metadata_json, created_at),
        )


def list_audit_events(
    tenant_id: str, limit: int = 50, action_filter: str | None = None,
    resource_type: str | None = None, resource_id: str | None = None,
) -> list[dict]:
    initialize_database()
    clauses = ["tenant_id = ?"]
    parameters: list = [tenant_id]
    if action_filter:
        clauses.append("action = ?")
        parameters.append(action_filter)
    if resource_type:
        clauses.append("resource_type = ?")
        parameters.append(resource_type)
    if resource_id:
        clauses.append("resource_id = ?")
        parameters.append(resource_id)
    parameters.append(limit)
    query = (
        "SELECT * FROM audit_events WHERE " + " AND ".join(clauses)
        + " ORDER BY created_at DESC, rowid DESC LIMIT ?"
    )
    with get_connection() as connection:
        rows = connection.execute(query, parameters).fetchall()
    return [dict(row) for row in rows]


def create_workflow_execution(
    execution_id: UUID, ticket_id: UUID, tenant_id: str, created_at: str,
) -> None:
    """Create a workflow trace and its successful intake stage."""
    initialize_database()
    with get_connection() as connection:
        connection.execute(
            """INSERT INTO workflow_executions
               (execution_id, tenant_id, ticket_id, status, current_stage, started_at, updated_at)
               VALUES (?, ?, ?, 'running', 'intake', ?, ?)""",
            (str(execution_id), tenant_id, str(ticket_id), created_at, created_at),
        )
        connection.execute(
            """INSERT INTO workflow_stage_events
               (event_id, execution_id, tenant_id, stage, status, attempt, started_at, completed_at, duration_ms)
               VALUES (?, ?, ?, 'intake', 'succeeded', 1, ?, ?, 0)""",
            (str(UUID(int=execution_id.int ^ 1)), str(execution_id), tenant_id, created_at, created_at),
        )


def record_workflow_stage(
    execution_id: UUID, tenant_id: str, stage: str, stage_status: str,
    occurred_at: str, error_code: str | None = None,
    idempotency_key: str | None = None,
) -> dict | None:
    """Append a stage transition once per optional tenant-scoped idempotency key."""
    initialize_database()
    request_hash = hashlib.sha256(json.dumps(
        {"stage": stage, "status": stage_status, "error_code": error_code},
        sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest()
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        execution = connection.execute(
            "SELECT * FROM workflow_executions WHERE execution_id = ? AND tenant_id = ?",
            (str(execution_id), tenant_id),
        ).fetchone()
        if execution is None:
            return None
        if idempotency_key:
            previous_key = connection.execute(
                """SELECT request_hash FROM workflow_stage_idempotency
                   WHERE tenant_id=? AND execution_id=? AND idempotency_key=?""",
                (tenant_id, str(execution_id), idempotency_key),
            ).fetchone()
            if previous_key:
                if previous_key["request_hash"] != request_hash:
                    raise ValueError("Idempotency-Key was already used with a different stage update")
                current = connection.execute(
                    "SELECT * FROM workflow_executions WHERE execution_id=? AND tenant_id=?",
                    (str(execution_id), tenant_id),
                ).fetchone()
                replayed = dict(current)
                replayed["_idempotent_replay"] = True
                return replayed
        prior = connection.execute(
            """SELECT attempt, started_at, status FROM workflow_stage_events
               WHERE execution_id = ? AND stage = ? ORDER BY rowid DESC LIMIT 1""",
            (str(execution_id), stage),
        ).fetchone()
        if stage_status == "started":
            if prior and prior["status"] == "started":
                raise ValueError("This stage already has an active attempt")
            if prior and prior["status"] == "succeeded":
                raise ValueError("A successful stage cannot be retried")
            attempt = (prior["attempt"] if prior else 0) + 1
            connection.execute(
                """INSERT INTO workflow_stage_events
                   (event_id, execution_id, tenant_id, stage, status, attempt, started_at)
                   VALUES (?, ?, ?, ?, 'started', ?, ?)""",
                (str(uuid4()), str(execution_id), tenant_id, stage, attempt, occurred_at),
            )
            connection.execute(
                """UPDATE workflow_executions SET status='running', current_stage=?,
                   retry_count=retry_count + ?, updated_at=?, completed_at=NULL, error_code=NULL
                   WHERE execution_id=? AND tenant_id=?""",
                (stage, 1 if attempt > 1 else 0, occurred_at, str(execution_id), tenant_id),
            )
        else:
            if not prior or prior["status"] != "started":
                raise ValueError("A stage must be started before it can finish")
            started_at = prior["started_at"]
            from datetime import datetime
            elapsed = max(0, int((datetime.fromisoformat(occurred_at) - datetime.fromisoformat(started_at)).total_seconds() * 1000))
            connection.execute(
                """INSERT INTO workflow_stage_events
                   (event_id, execution_id, tenant_id, stage, status, attempt, started_at, completed_at, duration_ms, error_code)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (str(uuid4()), str(execution_id), tenant_id, stage, stage_status, prior["attempt"], started_at, occurred_at, elapsed, error_code),
            )
            terminal = stage_status == "succeeded" and stage == "resolution"
            failed = stage_status == "failed"
            connection.execute(
                """UPDATE workflow_executions SET status=?, current_stage=?, updated_at=?,
                   completed_at=?, error_code=? WHERE execution_id=? AND tenant_id=?""",
                ("failed" if failed else "completed" if terminal else "running",
                 stage, occurred_at, occurred_at if failed or terminal else None,
                 error_code if failed else None, str(execution_id), tenant_id),
            )
        if idempotency_key:
            connection.execute(
                """INSERT INTO workflow_stage_idempotency
                   (tenant_id, execution_id, idempotency_key, request_hash)
                   VALUES (?, ?, ?, ?)""",
                (tenant_id, str(execution_id), idempotency_key, request_hash),
            )
        row = connection.execute(
            "SELECT * FROM workflow_executions WHERE execution_id=? AND tenant_id=?",
            (str(execution_id), tenant_id),
        ).fetchone()
    return dict(row)

def get_workflow_execution(execution_id: UUID, tenant_id: str) -> dict | None:
    initialize_database()
    with get_connection() as connection:
        execution = connection.execute(
            "SELECT * FROM workflow_executions WHERE execution_id=? AND tenant_id=?",
            (str(execution_id), tenant_id),
        ).fetchone()
        if execution is None:
            return None
        events = connection.execute(
            """SELECT stage, status, attempt, started_at, completed_at, duration_ms, error_code
               FROM workflow_stage_events WHERE execution_id=? AND tenant_id=? ORDER BY rowid""",
            (str(execution_id), tenant_id),
        ).fetchall()
    result = dict(execution)
    result["events"] = [dict(event) for event in events]
    return result


def get_workflow_metrics(tenant_id: str) -> dict:
    initialize_database()
    with get_connection() as connection:
        rows = connection.execute(
            """SELECT status, COUNT(*) AS count FROM workflow_executions
               WHERE tenant_id=? GROUP BY status""", (tenant_id,)
        ).fetchall()
        failures = connection.execute(
            """SELECT stage, error_code, COUNT(*) AS count FROM workflow_stage_events
               WHERE tenant_id=? AND status='failed' GROUP BY stage, error_code""", (tenant_id,)
        ).fetchall()
    return {
        "executions_by_status": {row["status"]: row["count"] for row in rows},
        "failures_by_stage": [dict(row) for row in failures],
    }
