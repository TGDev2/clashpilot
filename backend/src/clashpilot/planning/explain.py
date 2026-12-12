"""Explained recommendations of a plan (SPEC section 4, Trace). Pure module.

The explanations are built only from the trace of the plan, the problem and the simulator result:
every value they cite is computed here, and their texts come from `clashpilot.planning.messages`.
They are JSON structures (`{code, message, value}` entries) so that a later assistant can read
them, not free text only.

- The action of a task is explained by the trace decision whose `chosen` names that task. Without
  such a decision (an engine without trace), `why.reasons` holds `no_trace` and `counterfactual`
  is None.
- `counterfactual` compares `chosen` with the best other candidate of the decision whose score is
  not `INVALID_SCORE` (first one in the decision order on a tie): `score_delta` is
  `chosen.score - best.score`. `finish_delta_s` is the end the alternative task would have if
  started at its candidate start minus the simulated end of the chosen task; for a wait
  alternative it is the delay the wait puts on the start of the chosen task.
- A task the compiler made wait for storage upgrades (`Problem.storage_requires`, SPEC 4.2) first
  gets one `storage_required` reason per upgrade, naming the storage (`names`: data_id -> pack
  name) and its level.
- `reliability` is low on a fictional pack and high otherwise: the plan reads no resource (T06),
  so no resource lowers it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from clashpilot.planning.messages import entry
from clashpilot.planning.model import INVALID_SCORE, Candidate, Decision, Plan, Problem, Task
from clashpilot.planning.simulate import SimResult, effective_duration

HOUR_S = 3600

LOW_FACTORS = frozenset({"fictional_pack"})


def _decisions_by_task(trace: tuple[Decision, ...]) -> dict[str, Decision]:
    found: dict[str, Decision] = {}
    for decision in trace:
        name = decision.chosen.task_id
        if name is not None and name not in found:
            found[name] = decision
    return found


def _best_other(decision: Decision) -> Candidate | None:
    chosen = decision.chosen
    best: Candidate | None = None
    for candidate in decision.candidates:
        if (candidate.task_id, candidate.start) == (chosen.task_id, chosen.start):
            continue
        if candidate.score == INVALID_SCORE:
            continue
        if best is None or candidate.score > best.score:
            best = candidate
    return best


def counterfactual(problem: Problem, decision: Decision, chosen_end: int) -> dict[str, Any] | None:
    """The best valid alternative of `decision`, or None if it has none."""
    best = _best_other(decision)
    if best is None:
        return None
    tasks = {task.id: task for task in problem.tasks}
    alternative = tasks.get(best.task_id) if best.task_id is not None else None
    if alternative is not None:
        finish_delta = best.start + effective_duration(problem, alternative, best.start)
        finish_delta -= chosen_end
    else:
        finish_delta = best.start - decision.chosen.start
    return {
        "alternative_task_id": best.task_id,
        "score_delta": decision.chosen.score - best.score,
        "finish_delta_s": finish_delta,
    }


def _storage_reasons(
    problem: Problem, task: Task, names: Mapping[int, str]
) -> list[dict[str, Any]]:
    reasons = []
    for required in problem.storage_requires.get(task.id, ()):
        data_id, _, level = (int(part) for part in required.split(":"))
        name = names.get(data_id, str(data_id))
        reasons.append(entry("storage_required", required, name=name, level=level))
    return reasons


def _reasons(
    task: Task, decision: Decision | None, alternative: dict[str, Any] | None
) -> list[Any]:
    ratio = task.value / max(1, task.duration_s) * HOUR_S
    if decision is None:
        return [entry("no_trace"), entry("value_per_hour", ratio)]
    valid = sum(1 for candidate in decision.candidates if candidate.score != INVALID_SCORE)
    reasons = [
        entry("value_per_hour", ratio),
        entry("options_compared", valid),
        entry("chosen_score", decision.chosen.score),
    ]
    if alternative is not None:
        reasons.append(entry("ahead_of_alternative", alternative["score_delta"]))
    return reasons


def explain_plan(
    problem: Problem, plan: Plan, sim: SimResult, names: Mapping[int, str] | None = None
) -> dict[str, dict[str, Any]]:
    """Task id -> `{why, advantages, drawbacks, counterfactual}` for every planned assignment;
    `names` gives the storages their pack name in the `storage_required` reasons."""
    names = names if names is not None else {}
    tasks = {task.id: task for task in problem.tasks}
    decisions = _decisions_by_task(plan.trace)
    unlocked: dict[str, int] = {}
    for task in problem.tasks:
        for name in task.requires:
            unlocked[name] = unlocked.get(name, 0) + 1
    calendar = problem.calendar
    explained: dict[str, dict[str, Any]] = {}
    for assignment in plan.assignments:
        task = tasks[assignment.task_id]
        end = sim.metrics.ends.get(task.id, assignment.end)
        decision = decisions.get(task.id)
        alternative = counterfactual(problem, decision, end) if decision is not None else None

        advantages: list[dict[str, Any]] = []
        if unlocked.get(task.id):
            advantages.append(entry("unlocks", unlocked[task.id]))
        drawbacks: list[dict[str, Any]] = []
        if calendar.is_sleep(end):
            drawbacks.append(entry("ends_in_sleep", end))
        else:
            advantages.append(entry("ends_awake", end))
        if any(low <= end < high for low, high in calendar.preferred):
            advantages.append(entry("ends_in_preferred", end))

        explained[task.id] = {
            "why": {
                "reasons": [
                    *_storage_reasons(problem, task, names),
                    *_reasons(task, decision, alternative),
                ]
            },
            "advantages": advantages,
            "drawbacks": drawbacks,
            "counterfactual": alternative,
        }
    return explained


def reliability(*, fictional: bool) -> dict[str, Any]:
    """`{level, factors}` from the pack alone."""
    factors: list[dict[str, Any]] = []
    if fictional:
        factors.append(entry("fictional_pack", True))
    codes = {factor["code"] for factor in factors}
    level = "low" if codes & LOW_FACTORS else "high"
    return {"level": level, "factors": factors}
