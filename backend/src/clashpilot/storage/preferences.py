"""The plan preferences of each village and base (migration `0011_village_preferences.sql`).

One replaceable document per (village, base): the keys it holds fill those a `POST plans` body
lacks. The document is stored as received, so an absent key stays absent.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from typing import Any

from clashpilot.ingest.state import Village
from clashpilot.planning.service import canonical_json


def preferences(connection: sqlite3.Connection, village_id: str, base: Village) -> dict[str, Any]:
    """The stored document, `{}` when there is none."""
    row = connection.execute(
        "SELECT body_json FROM village_preferences WHERE village_id = ? AND base = ?",
        (village_id, base),
    ).fetchone()
    if row is None:
        return {}
    document: dict[str, Any] = json.loads(row["body_json"])
    return document


def put_preferences(
    connection: sqlite3.Connection,
    village_id: str,
    base: Village,
    document: Mapping[str, Any],
    updated_at: int,
) -> None:
    """Replace the document of the village and base."""
    connection.execute(
        "INSERT INTO village_preferences (village_id, base, body_json, updated_at) "
        "VALUES (?, ?, ?, ?) ON CONFLICT (village_id, base) DO UPDATE SET "
        "body_json = excluded.body_json, updated_at = excluded.updated_at",
        (village_id, base, canonical_json(dict(document)), updated_at),
    )
