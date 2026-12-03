"""Farm targets of an on-demand plan (E34, ADR-F1). Pure module.

Under `farm_mode="on_demand"` the plan assumes the player farms each payment in time; it tells
them what to farm before the end of their next session. A session is a maximal window where the
player can act (`AvailabilityCalendar.can_act`): the one holding `now`, else the next one. Its end
is the first calendar bound after its start where the player cannot act, or `until` when none
comes before (the calendar is only expanded that far).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from clashpilot.planning.simulate import calendar_bounds, next_can_act
from clashpilot.schedule.expand import AvailabilityCalendar

DAY_S = 86_400
SESSION_LOOKAHEAD_S = 8 * DAY_S  # a week of windows and a day more


def session(calendar: AvailabilityCalendar, now: int, until: int) -> tuple[int, int]:
    """`(start, end)` of the session holding `now`, or of the next one."""
    bounds = calendar_bounds(calendar)
    start = next_can_act(calendar, bounds, now)
    for bound in bounds:
        if bound > start and not calendar.can_act(bound):
            return start, min(bound, until)
    return start, until


def farm_targets(
    rows: Iterable[Mapping[str, Any]],
    costs: Mapping[str, Mapping[str, int]],
    calendar: AvailabilityCalendar,
    now: int,
    overdue: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """`{session_end, totals, payments}`: the planned starts of `rows` in `[now, session_end)`
    and the `overdue` ones (E37, planned before `now`, still to launch), each at its planned
    start with its effective cost (`costs`, by task id), and their sum per resource."""
    _, end = session(calendar, now, now + SESSION_LOOKAHEAD_S)
    selected = [
        *overdue,
        *(r for r in rows if r["status"] == "planned" and now <= r["start"] < end),
    ]
    payments = [
        {
            "task_id": row["task_id"],
            "name": row["name"],
            "at": row["start"],
            "cost": dict(costs.get(row["task_id"], {})),
        }
        for row in sorted(selected, key=lambda r: (r["start"], r["task_id"]))
    ]
    totals: dict[str, int] = {}
    for payment in payments:
        for name, amount in payment["cost"].items():
            if amount:
                totals[name] = totals.get(name, 0) + amount
    return {"session_end": end, "totals": totals, "payments": payments}
