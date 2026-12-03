"""Overdue starts of a stored plan (E37). Pure module.

A start is overdue at `now` when the plan planned it in `[plan_now, now)` and the journal holds
no `task_started` for its task: the player has not launched it yet, so `recommendations/now`
still lists it. Once its planned end is more than `OVERDUE_GRACE_S` before `now` it is expired:
no longer listed, and the plan is stale (it no longer describes the village).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from clashpilot.planning.journal import JournalEntry

OVERDUE_GRACE_S = 86_400


def started_tasks(entries: Iterable[JournalEntry]) -> frozenset[str]:
    """The task ids the journal marks as launched."""
    return frozenset(
        e.task_id for e in entries if e.type == "task_started" and e.task_id is not None
    )


def _due(
    rows: Iterable[Mapping[str, Any]], plan_now: int, now: int, started: frozenset[str]
) -> Iterator[Mapping[str, Any]]:
    for row in rows:
        if (
            row["status"] == "planned"
            and plan_now <= row["start"] < now
            and row["task_id"] not in started
        ):
            yield row


def overdue_rows(
    rows: Iterable[Mapping[str, Any]], plan_now: int, now: int, started: frozenset[str]
) -> list[Mapping[str, Any]]:
    """The overdue starts not yet expired, by planned start then task id."""
    found = [
        row for row in _due(rows, plan_now, now, started) if now - row["end"] <= OVERDUE_GRACE_S
    ]
    return sorted(found, key=lambda row: (row["start"], row["task_id"]))


def has_expired(
    rows: Iterable[Mapping[str, Any]], plan_now: int, now: int, started: frozenset[str]
) -> bool:
    """Some overdue start ended, as planned, more than `OVERDUE_GRACE_S` before `now`."""
    return any(now - row["end"] > OVERDUE_GRACE_S for row in _due(rows, plan_now, now, started))
