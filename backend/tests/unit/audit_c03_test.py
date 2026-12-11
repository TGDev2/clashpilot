"""Audit probe C03: with the default objective no builder may stay idle while a task could start.

Rule 1 of the brief: no builder ever stays idle. Strict sleep mode, ample funds, 60 fictional
tasks over the default 90 days, the objective `POST plans` uses. A builder is "avoidably idle"
when, at the end of its previous task, the player is awake and a task planned later on the same
builder is ready and would also end awake: the engine must start it then (a gap of at most one
login merge, 900 s, is tolerated). The asap `baseline` leaves no such gap; `rollout` and `auto`
wait up to 15 h because the soft login term outweighs the tiny discount of an earlier start,
and the idle term (1 - busy / capacity) cannot see a delay that still ends inside the horizon.
"""

from __future__ import annotations

import dataclasses

import pytest

import clashpilot.planning  # noqa: F401  (registers the engines)
from clashpilot.planning.model import Policy, Problem, ResourceModel
from clashpilot.planning.registry import PLANNERS
from clashpilot.planning.service import DEFAULT_OBJECTIVE
from clashpilot.planning.simulate import simulate
from support.instances import generate_problem
from support.problems import TEST_CONFIG

TOLERATED_S = 900


def _problem(seed: int) -> Problem:
    return dataclasses.replace(
        generate_problem(60, seed=seed, days=90, builders=2),
        policy=Policy(mode="strict"),
        resources=ResourceModel(
            initial={"gold": 10**9, "elixir": 10**9},
            cap={"gold": 10**10, "elixir": 10**10},
            income_per_hour={"gold": 0, "elixir": 0},
        ),
    )


@pytest.mark.parametrize("engine", ["baseline", "rollout", "auto"])
@pytest.mark.parametrize("seed", [1, 2])
def test_no_builder_waits_while_a_task_could_start(engine: str, seed: int) -> None:
    problem = _problem(seed)
    plan = PLANNERS[engine].solve(problem, DEFAULT_OBJECTIVE, TEST_CONFIG)
    assert simulate(problem, plan).valid
    done = {a.task_id: a.end for a in plan.assignments}
    tasks = {task.id: task for task in problem.tasks}
    calendar = problem.calendar
    worst = 0
    for slot in range(problem.lanes["builder"]):
        spans = sorted(
            (a for a in plan.assignments if a.lane == "builder" and a.lane_slot == slot),
            key=lambda a: a.start,
        )
        free = problem.now
        for index, assignment in enumerate(spans):
            if assignment.start > free and calendar.can_act(free):
                for later in spans[index:]:
                    ready = all(done.get(r, 0) <= free for r in tasks[later.task_id].requires)
                    ends_awake = not calendar.is_sleep(free + later.end - later.start)
                    if ready and ends_awake:
                        worst = max(worst, assignment.start - free)
                        break
            free = assignment.end
    assert worst <= TOLERATED_S, (
        f"AUDIT-C03 {engine} seed {seed}: a builder waited {worst / 3600:.1f} h "
        "while a ready task could start and end awake"
    )
