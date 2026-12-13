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
                received_at TEXT NOT NULL
            )
            """
        )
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
