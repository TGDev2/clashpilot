"""The journal of each village (migration `0007_journal.sql`), per base through its plans."""

from __future__ import annotations

import json
import sqlite3

from clashpilot.ingest.state import Village
from clashpilot.planning.journal import JournalEntry
from clashpilot.planning.service import canonical_json


def add_entry(
    connection: sqlite3.Connection,
    village_id: str,
    entry: JournalEntry,
    plan_id: int | None,
    created_at: int,
) -> int:
    """Store one event; return its `entry_id`."""
    cursor = connection.execute(
        "INSERT INTO journal (village_id, type, at, task_id, payload, plan_id, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            village_id,
            entry.type,
            entry.at,
            entry.task_id,
            canonical_json(dict(entry.payload)),
            plan_id,
            created_at,
        ),
    )
    entry_id = cursor.lastrowid
    assert entry_id is not None
    return entry_id


def last_entry_id(connection: sqlite3.Connection, village_id: str, base: Village) -> int | None:
    """The largest `entry_id` of the journal of `base` (same rule as `entries`), None if empty.

    A plan write compares it before and after the computation (ADR-A2). The last element of
    `entries` would not do: they are ordered by `at`, and an event dated earlier may come later."""
    row = connection.execute(
        "SELECT MAX(j.entry_id) FROM journal j LEFT JOIN plans p ON p.plan_id = j.plan_id "
        "WHERE j.village_id = ? AND COALESCE(p.base, 'home') = ?",
        (village_id, base),
    ).fetchone()
    found: int | None = row[0]
    return found


def entries(
    connection: sqlite3.Connection, village_id: str, base: Village | None = None
) -> tuple[JournalEntry, ...]:
    """Every event of the village, oldest first; with `base`, those of the plans of that base
    (E32). An event whose plan is gone (`plan_id` null) belongs to the main village, as every
    plan stored before the builder base."""
    if base is None:
        rows = connection.execute(
            "SELECT entry_id, type, at, task_id, payload, plan_id FROM journal "
            "WHERE village_id = ? ORDER BY at, entry_id",
            (village_id,),
        ).fetchall()
    else:
        rows = connection.execute(
            "SELECT j.entry_id, j.type, j.at, j.task_id, j.payload, j.plan_id FROM journal j "
            "LEFT JOIN plans p ON p.plan_id = j.plan_id "
            "WHERE j.village_id = ? AND COALESCE(p.base, 'home') = ? ORDER BY j.at, j.entry_id",
            (village_id, base),
        ).fetchall()
    return tuple(
        JournalEntry(
            entry_id=row["entry_id"],
            type=row["type"],
            at=row["at"],
            task_id=row["task_id"],
            payload=json.loads(row["payload"]),
            plan_id=row["plan_id"],
        )
        for row in rows
    )
