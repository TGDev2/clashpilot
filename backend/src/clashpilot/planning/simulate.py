"""The exact simulator, single judge of every plan whatever its engine (SPEC section 4, ADR-4).

It works to the second in integer arithmetic and judges time only (ADR-T1): lanes, requirements,
the player's availability, sleep, hero windows, logins and the duration modifiers. Pure module:
`now` and every instant come from the problem and the plan.

A frozen job occupies its lane and satisfies `requires`, but the rules about starts and ends
(availability, sleep, tolerance, past start, logins, hero windows) only judge the assignments of
the plan.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from operator import itemgetter

from clashpilot.planning.model import Assignment, Modifier, Plan, Problem, Task
from clashpilot.schedule.expand import AvailabilityCalendar

DAY_S = 86_400
HERO_TAG = "hero"

Interval = tuple[int, int]
Accepted = tuple[Assignment, Task]


@dataclass(frozen=True)
class Violation:
    code: str
    task_id: str | None = None
    at: int | None = None
    detail: str = ""


@dataclass(frozen=True)
class SimMetrics:
    tasks_planned: int = 0
    tasks_completed: int = 0  # planned tasks ending at or before horizon_end
    ends: Mapping[str, int] = field(default_factory=dict)  # task id -> end
    busy_s: int = 0  # lane time used in [now, horizon_end], frozen jobs included
    ends_in_sleep: int = 0
    ends_in_preferred: int = 0
    logins: int = 0
    logins_per_day: float = 0.0
    perturbation: float = 0.0


@dataclass(frozen=True)
class SimResult:
    valid: bool
    violations: tuple[Violation, ...]
    metrics: SimMetrics


# --------------------------------------------------------------------------- modifiers


def _scaled_up(amount: int, pct: int) -> int:
    """`amount * pct / 100`, rounded up to the next integer."""
    return -(-amount * pct // 100)


def _active(problem: Problem, lane: str, start: int) -> list[Modifier]:
    return [m for m in problem.modifiers if m.lane == lane and m.start <= start < m.end]


def effective_duration(problem: Problem, task: Task, start: int) -> int:
    """Duration of `task` started at `start`, with the modifiers active at that instant."""
    duration = task.duration_s
    for modifier in _active(problem, task.lane, start):
        duration = _scaled_up(duration, modifier.duration_pct)
    return duration


def hero_blocked(problem: Problem, task: Task, start: int, end: int) -> bool:
    """Does `task`, a hero upgrade running over `[start, end)`, overlap a hero blackout window?"""
    if HERO_TAG not in task.tags:
        return False
    return any(min(end, high) > max(start, low) for low, high in problem.hero_blackouts)


# --------------------------------------------------------------------------- calendar helpers


def _contains(intervals: Sequence[Interval], t: int) -> bool:
    index = bisect_right(intervals, t, key=itemgetter(0)) - 1
    return index >= 0 and t < intervals[index][1]


def calendar_bounds(calendar: AvailabilityCalendar) -> list[int]:
    spans = (*calendar.sleep, *calendar.work, *calendar.absence, *calendar.available)
    return sorted({bound for span in spans for bound in span})


def next_can_act(calendar: AvailabilityCalendar, bounds: Sequence[int], t: int) -> int:
    """First instant at or after `t` where the player can act.

    `can_act` only changes at an interval bound, and holds after the last one.
    """
    if calendar.can_act(t):
        return t
    for bound in bounds[bisect_right(bounds, t) :]:
        if calendar.can_act(bound):
            return bound
    return t


# --------------------------------------------------------------------------- checks


def _screen(problem: Problem, plan: Plan) -> tuple[list[Accepted], list[Violation]]:
    """Keep the assignments that name a task of the problem once; report the others."""
    tasks = {task.id: task for task in problem.tasks}
    frozen = {job.task_id for job in problem.frozen}
    accepted: list[Accepted] = []
    violations: list[Violation] = []
    seen: set[str] = set()
    ordered = sorted(
        plan.assignments, key=lambda a: (a.start, a.lane, a.lane_slot, a.task_id, a.end)
    )
    for assignment in ordered:
        name, start = assignment.task_id, assignment.start
        task = tasks.get(name)
        if name in frozen:
            violations.append(Violation("modified_frozen", name, start))
        elif task is None:
            violations.append(Violation("unknown_task", name, start))
        elif name in seen:
            violations.append(Violation("duplicate_task", name, start))
        else:
            seen.add(name)
            if assignment.lane != task.lane:
                violations.append(Violation("wrong_lane", name, start, task.lane))
            expected = start + effective_duration(problem, task, start)
            if assignment.end != expected:
                violations.append(Violation("duration_mismatch", name, start, str(expected)))
            accepted.append((assignment, task))
    return accepted, violations


def _timing_violations(problem: Problem, accepted: Sequence[Accepted]) -> list[Violation]:
    calendar, policy = problem.calendar, problem.policy
    bounds = calendar_bounds(calendar) if policy.mode == "tolerance" else []
    violations: list[Violation] = []
    for assignment, task in accepted:
        name, start, end = assignment.task_id, assignment.start, assignment.end
        if start < problem.now:
            violations.append(Violation("past_start", name, start))
        if hero_blocked(problem, task, start, end):
            violations.append(Violation("hero_unavailable", name, start))
        if not calendar.can_act(start):
            violations.append(Violation("start_outside_availability", name, start))
        if policy.mode == "strict" and calendar.is_sleep(end):
            violations.append(Violation("end_in_sleep", name, end))
        if policy.mode == "tolerance":
            wait = next_can_act(calendar, bounds, end) - end
            if wait > policy.tolerance_s:
                violations.append(Violation("idle_beyond_tolerance", name, end, str(wait)))
    return violations


def _precedence_violations(problem: Problem, accepted: Sequence[Accepted]) -> list[Violation]:
    done_at = {job.task_id: job.end for job in problem.frozen}
    done_at.update((assignment.task_id, assignment.end) for assignment, _ in accepted)
    violations: list[Violation] = []
    for assignment, task in accepted:
        for required in task.requires:
            end = done_at.get(required)
            if end is None or end > assignment.start:
                violations.append(
                    Violation("precedence", assignment.task_id, assignment.start, required)
                )
    return violations


def _capacity_violations(problem: Problem, accepted: Sequence[Accepted]) -> list[Violation]:
    """Slots out of range, two jobs on one slot at once, or more jobs than the lane holds.

    A conflict between frozen jobs only is not the plan's doing and is not reported.
    """
    spans: dict[str, list[tuple[int, int, int, str | None]]] = defaultdict(list)
    for job in problem.frozen:
        if not job.extra:
            spans[job.lane].append((job.start, job.end, job.lane_slot, None))
    for assignment, _ in accepted:
        spans[assignment.lane].append(
            (assignment.start, assignment.end, assignment.lane_slot, assignment.task_id)
        )

    flagged: dict[str, int] = {}
    for lane in sorted(spans):
        capacity = problem.lanes.get(lane, 0)
        lane_spans = sorted(spans[lane], key=lambda s: (s[0], s[1], s[2], s[3] or ""))
        for start, _, slot, name in lane_spans:
            if name is not None and not 0 <= slot < capacity:
                flagged.setdefault(name, start)

        by_slot: dict[int, list[tuple[int, int, int, str | None]]] = defaultdict(list)
        for span in lane_spans:
            by_slot[span[2]].append(span)
        for same_slot in by_slot.values():
            last_end, last_name = None, None
            for start, end, _, name in same_slot:
                if last_end is not None and start < last_end:
                    culprit = name if name is not None else last_name
                    if culprit is not None:
                        flagged.setdefault(culprit, start)
                if last_end is None or end > last_end:
                    last_end, last_name = end, name

        # Ends before starts at the same instant: intervals are half-open.
        events = sorted(
            [(start, 1, name or "") for start, end, _, name in lane_spans if end > start]
            + [(end, 0, name or "") for start, end, _, name in lane_spans if end > start]
        )
        active = 0
        planned: set[str] = set()
        for t, starting, name in events:
            if not starting:
                active -= 1
                planned.discard(name)
                continue
            active += 1
            if name:
                planned.add(name)
            if active > capacity and planned:
                flagged.setdefault(name or min(planned), t)
    return [Violation("lane_capacity", name, at) for name, at in flagged.items()]


def _login_starts(problem: Problem, accepted: Sequence[Accepted]) -> list[int]:
    """First start of each login: a maximal group of starts at most `login_merge_s` apart."""
    logins: list[int] = []
    previous: int | None = None
    for start in sorted(assignment.start for assignment, _ in accepted):
        if previous is None or start - previous > problem.policy.login_merge_s:
            logins.append(start)
        previous = start
    return logins


def _login_violations(problem: Problem, logins: Sequence[int]) -> list[Violation]:
    limit = problem.policy.max_logins_per_day
    if limit is None:
        return []
    first_of_day: dict[date, int] = {}
    per_day: Counter[date] = Counter()
    for start in logins:
        day = problem.calendar.local_day(start)
        first_of_day.setdefault(day, start)
        per_day[day] += 1
    return [
        Violation("logins_exceeded", None, first_of_day[day], f"{day}: {count}")
        for day, count in per_day.items()
        if count > limit
    ]


# --------------------------------------------------------------------------- entry point


def _overlap(start: int, end: int, low: int, high: int) -> int:
    return max(0, min(end, high) - max(start, low))


def simulate(
    problem: Problem,
    plan: Plan,
    reference: Plan | None = None,
) -> SimResult:
    """Judge `plan` against `problem`; `reference` only feeds the perturbation metric."""
    accepted, violations = _screen(problem, plan)
    violations += _timing_violations(problem, accepted)
    violations += _precedence_violations(problem, accepted)
    violations += _capacity_violations(problem, accepted)
    logins = _login_starts(problem, accepted)
    violations += _login_violations(problem, logins)

    now, horizon_end = problem.now, problem.horizon_end
    horizon = max(1, horizon_end - now)
    calendar = problem.calendar
    busy = sum(
        _overlap(job.start, job.end, now, horizon_end) for job in problem.frozen if not job.extra
    ) + sum(_overlap(a.start, a.end, now, horizon_end) for a, _ in accepted)
    perturbation = 0.0
    if reference is not None:
        reference_starts = {a.task_id: a.start for a in reference.assignments}
        moves = [
            abs(a.start - reference_starts[a.task_id])
            for a, _ in accepted
            if a.task_id in reference_starts
        ]
        perturbation = sum(moves) / (max(1, len(moves)) * horizon)
    metrics = SimMetrics(
        tasks_planned=len(accepted),
        tasks_completed=sum(1 for a, _ in accepted if a.end <= horizon_end),
        ends={a.task_id: a.end for a, _ in accepted},
        busy_s=busy,
        ends_in_sleep=sum(1 for a, _ in accepted if calendar.is_sleep(a.end)),
        ends_in_preferred=sum(1 for a, _ in accepted if _contains(calendar.preferred, a.end)),
        logins=len(logins),
        logins_per_day=len(logins) / max(1.0, horizon / DAY_S),
        perturbation=perturbation,
    )
    ordered = tuple(
        sorted(violations, key=lambda v: (v.at or 0, v.code, v.task_id or "", v.detail))
    )
    return SimResult(valid=not ordered, violations=ordered, metrics=metrics)
