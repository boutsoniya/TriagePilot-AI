import os
import sqlite3
from pathlib import Path
from uuid import UUID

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
        ticket_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(tickets)")
        }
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
            CREATE TABLE IF NOT EXISTS knowledge_documents (
                document_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                source TEXT NOT NULL,
                category TEXT NOT NULL
            )
            """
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


def save_ticket(ticket_id: UUID, ticket: TicketCreate, received_at: str) -> None:
    initialize_database()
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO tickets (
                ticket_id, subject, message, customer_id, channel, status, received_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(ticket_id),
                ticket.subject,
                ticket.message,
                ticket.customer_id,
                ticket.channel.value,
                "received",
                received_at,
            ),
        )


def find_ticket(ticket_id: UUID) -> dict | None:
    initialize_database()
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM tickets WHERE ticket_id = ?",
            (str(ticket_id),),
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


def list_review_items(status_filter: str = "pending") -> list[dict]:
    initialize_database()
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT r.*, t.subject, t.customer_id
            FROM review_items r JOIN tickets t ON t.ticket_id = r.ticket_id
            WHERE r.status = ?
            ORDER BY r.created_at ASC
            """,
            (status_filter,),
        ).fetchall()
    return [dict(row) for row in rows]


def find_review_item(review_id: UUID) -> dict | None:
    initialize_database()
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT r.*, t.subject, t.customer_id
            FROM review_items r JOIN tickets t ON t.ticket_id = r.ticket_id
            WHERE r.review_id = ?
            """,
            (str(review_id),),
        ).fetchone()
    return dict(row) if row else None


def decide_review_item(
    review_id: UUID, decision: str, reviewer: str,
    final_response: str | None, note: str | None, decided_at: str,
) -> dict | None:
    initialize_database()
    with get_connection() as connection:
        cursor = connection.execute(
            """
            UPDATE review_items
            SET status = ?, decision = ?, reviewer = ?, final_response = ?, note = ?, decided_at = ?
            WHERE review_id = ? AND status = 'pending'
            """,
            (decision, decision, reviewer, final_response, note, decided_at, str(review_id)),
        )
        if cursor.rowcount != 1:
            return None
    return find_review_item(review_id)



def get_review_metrics() -> dict:
    """Return aggregate ticket and review counts for the demo metrics endpoint."""
    initialize_database()
    with get_connection() as connection:
        ticket_total = connection.execute(
            "SELECT COUNT(*) AS count FROM tickets"
        ).fetchone()["count"]
        review_total = connection.execute(
            "SELECT COUNT(*) AS count FROM review_items"
        ).fetchone()["count"]
        rows = connection.execute(
            "SELECT status, COUNT(*) AS count FROM review_items GROUP BY status"
        ).fetchall()
    by_status = {row["status"]: row["count"] for row in rows}
    resolved_total = 0
    with get_connection() as connection:
        resolved_total = connection.execute(
            "SELECT COUNT(*) AS count FROM tickets WHERE resolution_status = 'resolved'"
        ).fetchone()["count"]
    return {
        "tickets_total": ticket_total,
        "resolved_tickets": resolved_total,
        "reviews_total": review_total,
        "reviews_by_status": by_status,
    }



def set_ticket_resolution(
    ticket_id: UUID, resolved: bool, resolved_by: str, note: str,
    resolved_at: str | None,
) -> dict | None:
    """Record an agent-confirmed outcome separately from review approval."""
    initialize_database()
    with get_connection() as connection:
        cursor = connection.execute(
            """
            UPDATE tickets
            SET resolution_status = ?, resolution_note = ?, resolved_by = ?, resolved_at = ?
            WHERE ticket_id = ?
            """,
            (
                "resolved" if resolved else "open",
                note,
                resolved_by,
                resolved_at,
                str(ticket_id),
            ),
        )
        if cursor.rowcount != 1:
            return None
        row = connection.execute(
            "SELECT * FROM tickets WHERE ticket_id = ?", (str(ticket_id),)
        ).fetchone()
    return dict(row) if row else None
