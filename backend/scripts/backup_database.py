"""Create a consistent SQLite backup using SQLite's online backup API."""
import argparse
import os
import sqlite3
from pathlib import Path
from uuid import uuid4

from backend.app.database import database_path


def backup_database(source: Path, destination: Path) -> Path:
    """Copy a live SQLite database consistently and verify the resulting file."""
    source = source.expanduser().resolve()
    destination = destination.expanduser().resolve()
    if source == destination:
        raise ValueError("Backup destination must differ from the source database")
    if not source.is_file():
        raise FileNotFoundError(f"Source database does not exist: {source}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{uuid4().hex}.tmp")
    try:
        with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as source_connection:
            with sqlite3.connect(temporary) as backup_connection:
                source_connection.backup(backup_connection)
                result = backup_connection.execute("PRAGMA integrity_check").fetchone()
                if not result or result[0] != "ok":
                    raise sqlite3.DatabaseError("Backup integrity check failed")
        os.replace(temporary, destination)
    finally:
        if temporary.exists():
            temporary.unlink()
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=database_path(),
                        help="SQLite database path (defaults to DATABASE_PATH)")
    parser.add_argument("--destination", type=Path, required=True,
                        help="Destination file for the verified SQLite backup")
    args = parser.parse_args()
    saved = backup_database(args.source, args.destination)
    print(f"Verified SQLite backup created: {saved}")


if __name__ == "__main__":
    main()
