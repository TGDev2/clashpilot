"""Unit tests of the overdue starts of a stored plan (E37) and their farm payments."""

from __future__ import annotations

from typing import Any

from clashpilot.planning.farm import farm_targets
from clashpilot.planning.journal import JournalEntry
from clashpilot.planning.overdue import (
    OVERDUE_GRACE_S,
    has_expired,
    overdue_rows,
    started_tasks,
)
from support.problems import HOUR, NOW, make_calendar

PLAN_NOW = NOW


def row(task_id: str, start: int, end: int, status: str = "planned") -> dict[str, Any]:
    return {"task_id": task_id, "name": task_id, "start": start, "end": end, "status": status}


ROWS = [
    row("before", PLAN_NOW - HOUR, PLAN_NOW + HOUR),  # before the plan's now
    row("b", PLAN_NOW + HOUR, PLAN_NOW + 2 * HOUR),
    row("a", PLAN_NOW, PLAN_NOW + 3 * HOUR),
    row("frozen", PLAN_NOW, PLAN_NOW + HOUR, status="frozen"),
    row("later", PLAN_NOW + 5 * HOUR, PLAN_NOW + 6 * HOUR),
]


def entry(type_: str, task_id: str | None) -> JournalEntry:
    return JournalEntry(entry_id=1, type=type_, at=PLAN_NOW, task_id=task_id, payload={})


def ids(rows: list[Any]) -> list[str]:
    return [r["task_id"] for r in rows]


def test_started_tasks_keeps_the_task_started_entries_only() -> None:
    entries = [entry("task_started", "a"), entry("task_finished", "b"), entry("potion", None)]
    assert started_tasks(entries) == frozenset({"a"})


def test_overdue_rows_are_the_planned_starts_since_the_plan_now_ordered_by_start() -> None:
    now = PLAN_NOW + 5 * HOUR  # "later" starts at the clock: a future start
    assert ids(overdue_rows(ROWS, PLAN_NOW, now, frozenset())) == ["a", "b"]
    assert ids(overdue_rows(ROWS, PLAN_NOW, PLAN_NOW, frozenset())) == []


def test_a_started_task_is_not_overdue() -> None:
    now = PLAN_NOW + 2 * HOUR
    assert ids(overdue_rows(ROWS, PLAN_NOW, now, frozenset({"a"}))) == ["b"]


def test_an_overdue_start_expires_strictly_after_the_grace_from_its_end() -> None:
    edge = PLAN_NOW + 2 * HOUR + OVERDUE_GRACE_S  # end of "b" + grace
    assert ids(overdue_rows(ROWS, PLAN_NOW, edge, frozenset())) == ["a", "b", "later"]
    assert not has_expired(ROWS, PLAN_NOW, edge, frozenset())
    assert ids(overdue_rows(ROWS, PLAN_NOW, edge + 1, frozenset())) == ["a", "later"]
    assert has_expired(ROWS, PLAN_NOW, edge + 1, frozenset())
    # A launched task never makes the plan stale.
    assert not has_expired(ROWS, PLAN_NOW, edge + 1, frozenset({"b"}))


def test_farm_targets_add_the_overdue_payments_at_their_planned_start() -> None:
    now = PLAN_NOW + 2 * HOUR
    costs = {"a": {"gold": 10}, "b": {"gold": 5, "elixir": 2}, "later": {"gold": 1}}
    overdue = overdue_rows(ROWS, PLAN_NOW, now, frozenset())

    targets = farm_targets(ROWS, costs, make_calendar(), now, overdue)

    assert [(p["task_id"], p["at"]) for p in targets["payments"]] == [
        ("a", PLAN_NOW),
        ("b", PLAN_NOW + HOUR),
        ("later", PLAN_NOW + 5 * HOUR),
    ]
    assert targets["totals"] == {"gold": 16, "elixir": 2}
    without = farm_targets(ROWS, costs, make_calendar(), now)
    assert ids(without["payments"]) == ["later"]
