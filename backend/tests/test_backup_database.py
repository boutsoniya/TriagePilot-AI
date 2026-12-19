import sqlite3

import pytest

from backend.scripts.backup_database import backup_database


def test_backup_database_copies_live_sqlite_data_and_passes_integrity_check(tmp_path):
    source = tmp_path / "source.db"
    destination = tmp_path / "backups" / "snapshot.db"
    with sqlite3.connect(source) as connection:
        connection.execute("CREATE TABLE tickets (ticket_id TEXT PRIMARY KEY, subject TEXT)")
        connection.execute("INSERT INTO tickets VALUES ('ticket-1', 'Invoice help')")

    result = backup_database(source, destination)

    assert result == destination.resolve()
    with sqlite3.connect(destination) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("SELECT subject FROM tickets").fetchone()[0] == "Invoice help"


def test_backup_database_rejects_missing_source(tmp_path):
    with pytest.raises(FileNotFoundError):
        backup_database(tmp_path / "missing.db", tmp_path / "backup.db")


def test_backup_database_rejects_same_source_and_destination(tmp_path):
    source = tmp_path / "source.db"
    with sqlite3.connect(source):
        pass

    with pytest.raises(ValueError, match="must differ"):
        backup_database(source, source)
