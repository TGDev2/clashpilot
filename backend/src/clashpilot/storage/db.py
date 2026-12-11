"""SQLite access: one connection per request and a generic numbered-migration runner.

Migration files live in `migrations/*.sql`. The runner applies every file whose name is absent
from `schema_migrations`, whatever its number, so files delivered out of order by parallel
tasks are never skipped. Files must not contain transaction control: each one runs in its own
transaction together with its `schema_migrations` row.

A file whose first line is `-- destructive` rewrites or drops stored data (SPEC 4.4, ADR-T5).
Before anything pending is applied to a database that already carries a migration, the database is
copied once, by `sqlite3.Connection.backup`, to `clashpilot.before-<name of the first destructive
pending file, without .sql>.db` next to it. An existing copy is never overwritten; a new or
in-memory database gets none.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

DB_FILENAME = "clashpilot.db"
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"

DESTRUCTIVE_MARK = "-- destructive"

_MIGRATION_LOCK = threading.Lock()


def connect(data_dir: Path) -> sqlite3.Connection:
    """Open the database of `data_dir` (created if needed) with WAL and foreign keys on."""
    data_dir.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(data_dir / DB_FILENAME, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA foreign_keys=ON")
    return connection


def migrate(connection: sqlite3.Connection, migrations_dir: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply every migration file missing from `schema_migrations`; return the applied names."""
    with _MIGRATION_LOCK:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "name TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        connection.commit()
        done = {row[0] for row in connection.execute("SELECT name FROM schema_migrations")}
        pending = [
            path
            for path in sorted(migrations_dir.glob("*.sql"), key=lambda p: p.name)
            if path.name not in done
        ]
        destructive = next((path for path in pending if is_destructive(path)), None)
        if done and destructive is not None:
            backup_before(connection, destructive)
        applied: list[str] = []
        for path in pending:
            name = path.name.replace("'", "''")
            script = (
                f"BEGIN;\n{path.read_text(encoding='utf-8')}\n;"
                f"\nINSERT INTO schema_migrations (name) VALUES ('{name}');\nCOMMIT;"
            )
            try:
                connection.executescript(script)
            except sqlite3.Error:
                connection.rollback()
                raise
            applied.append(path.name)
        return applied


def is_destructive(path: Path) -> bool:
    """True when the first line of the migration file is `-- destructive` (any line ending)."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        first = handle.readline()
    return first.strip() == DESTRUCTIVE_MARK


def backup_path(database: Path, migration: Path) -> Path:
    return database.parent / f"clashpilot.before-{migration.stem}.db"


def backup_before(connection: sqlite3.Connection, migration: Path) -> Path | None:
    """Copy the database of `connection` before `migration`; return the copy, None when the
    database lives in memory. An existing copy is left as it is."""
    main = next(
        (row[2] for row in connection.execute("PRAGMA database_list") if row[1] == "main"), ""
    )
    if not main:
        return None
    target = backup_path(Path(main), migration)
    if target.exists():
        return target
    partial = target.with_name(target.name + ".partial")
    destination = sqlite3.connect(partial)
    try:
        connection.backup(destination)
    finally:
        destination.close()
    os.replace(partial, target)
    return target


@contextmanager
def open_db(data_dir: Path, migrations_dir: Path = MIGRATIONS_DIR) -> Iterator[sqlite3.Connection]:
    """Per-request connection, migrated, committed on success, rolled back on error."""
    connection = connect(data_dir)
    try:
        migrate(connection, migrations_dir)
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()
