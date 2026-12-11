"""Plan quality measured by the bench itself from the assignments (SPEC 4.6), never read from the
engine's score. Pure functions: no I/O, inputs left unchanged.

An assignment is a mapping carrying `task_id`, `lane`, `start` and `end` (epoch seconds).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

LOGIN_GROUP_S = 900
DAY_S = 86_400

Assignment = Mapping[str, Any]


def idle_s(assignments: Sequence[Assignment], lanes: Mapping[str, int], now: int) -> dict[str, int]:
    """Per lane: capacity x (last end of the lane - now) minus the time its assignments occupy."""
    idle: dict[str, int] = {}
    for lane, capacity in lanes.items():
        mine = [a for a in assignments if a["lane"] == lane]
        last = max((int(a["end"]) for a in mine), default=now)
        busy = sum(int(a["end"]) - int(a["start"]) for a in mine)
        idle[lane] = int(capacity) * max(0, last - now) - busy
    return idle


def _inside(t: int, windows: Iterable[Sequence[int]]) -> bool:
    return any(int(start) <= t < int(end) for start, end in windows)


def sleep_ends(assignments: Sequence[Assignment], windows: Sequence[Sequence[int]]) -> int:
    """Number of assignments ending inside a sleep window (half-open `[start, end)`)."""
    return sum(1 for a in assignments if _inside(int(a["end"]), windows))


def login_instants(assignments: Sequence[Assignment]) -> list[int]:
    """Distinct start instants, a start within 900 s of the first start of its group joining it."""
    groups: list[int] = []
    for start in sorted({int(a["start"]) for a in assignments}):
        if not groups or start - groups[-1] > LOGIN_GROUP_S:
            groups.append(start)
    return groups


def logins_per_day(assignments: Sequence[Assignment], days: float) -> float:
    """Distinct login instants (starts grouped at 900 s) divided by `days`."""
    return len(login_instants(assignments)) / days if days > 0 else 0.0


def goal_finish_s(assignments: Sequence[Assignment], target: str | None) -> int | None:
    """End of the task `target` (the aimed town hall level), or the last end when `target` is
    None; None when that task is not planned or nothing is."""
    if target is None:
        return max((int(a["end"]) for a in assignments), default=None)
    return next((int(a["end"]) for a in assignments if a["task_id"] == target), None)


def plan_days(assignments: Sequence[Assignment], now: int) -> float:
    """Length of the plan in days, from now to its last end, at least one day."""
    last = max((int(a["end"]) for a in assignments), default=now)
    return max(1.0, (last - now) / DAY_S)


def quality(
    assignments: Sequence[Assignment],
    *,
    lanes: Mapping[str, int],
    now: int,
    sleep: Sequence[Sequence[int]],
    target: str | None,
) -> dict[str, Any]:
    """Every quality measure of a plan, on its planned assignments only."""
    planned = [a for a in assignments if a.get("status", "planned") == "planned"]
    return {
        "planned": len(planned),
        "goal_finish_s": goal_finish_s(planned, target),
        "idle_s": idle_s(planned, lanes, now),
        "sleep_ends": sleep_ends(planned, sleep),
        "logins_per_day": round(logins_per_day(planned, plan_days(planned, now)), 6),
    }
