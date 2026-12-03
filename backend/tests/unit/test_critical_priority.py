"""Unit tests of `prioritize_critical` (plan option `critical_path`, E24)."""

from __future__ import annotations

import dataclasses

from clashpilot.planning.critical import critical_path, prioritize_critical
from clashpilot.planning.model import Task
from support.problems import HOUR, make_problem, make_task


def town_hall(requires: tuple[str, ...] = ()) -> Task:
    return make_task(
        "1:0:10", duration_s=5 * HOUR, requires=requires, tags=("town_hall",), category="town_hall"
    )


def hero(name: str, hours: int, requires: tuple[str, ...] = ()) -> Task:
    return make_task(
        name, duration_s=hours * HOUR, requires=requires, tags=("hero",), category="hero"
    )


def ratio(task: Task) -> float:
    return task.value / max(1, task.duration_s)


def test_a_problem_without_town_hall_is_unchanged() -> None:
    problem = make_problem(tasks=(hero("2001:0:2", 10), make_task("3001:0:2", duration_s=HOUR)))
    assert prioritize_critical(problem) is problem


def test_a_task_without_float_dominates_every_task_with_float() -> None:
    tasks = (
        hero("2001:0:2", 10),
        hero("2001:0:3", 20, ("2001:0:2",)),
        # Short and worth a lot: the best ratio of the problem before the option.
        make_task("3001:0:2", duration_s=HOUR, value=100.0),
        make_task("3002:0:2", duration_s=2 * HOUR),
        town_hall(),
        # Depends on the town hall: no float, left as it is.
        make_task("4001:0:1", duration_s=HOUR, requires=("1:0:10",)),
    )
    problem = make_problem(tasks=tasks, lanes={"builder": 3})
    floats = critical_path(problem).float_s
    assert floats["2001:0:2"] == floats["2001:0:3"] == 0
    assert floats["3001:0:2"] > 0 and floats["3002:0:2"] > 0

    raised = {task.id: task for task in prioritize_critical(problem).tasks}
    lowest_critical = min(ratio(raised[name]) for name in ("2001:0:2", "2001:0:3"))
    for name in ("3001:0:2", "3002:0:2", "1:0:10"):
        assert ratio(raised[name]) < lowest_critical, name
    assert raised["4001:0:1"] == problem.tasks[-1]
    # Only the values change.
    for before in problem.tasks:
        assert dataclasses.replace(raised[before.id], value=before.value) == before
        assert raised[before.id].value >= before.value


def test_a_smaller_float_weighs_more() -> None:
    tasks = (
        hero("2001:0:2", 40),
        make_task("3001:0:2", duration_s=HOUR),
        make_task("3002:0:2", duration_s=HOUR),
        make_task("3002:0:3", duration_s=30 * HOUR, requires=("3002:0:2",)),
        town_hall(),
    )
    problem = make_problem(tasks=tasks, lanes={"builder": 4})
    floats = critical_path(problem).float_s
    assert floats["3002:0:2"] < floats["3001:0:2"]
    raised = {task.id: task for task in prioritize_critical(problem).tasks}
    assert raised["3002:0:2"].value > raised["3001:0:2"].value


def _work_bound_problem() -> tuple[Task, ...]:
    """One builder: a 72 h hero chain next to ten 2 h tasks, so the builder work fixes the date."""
    return (
        hero("2001:0:2", 24),
        hero("2001:0:3", 24, ("2001:0:2",)),
        hero("2001:0:4", 24, ("2001:0:3",)),
        # Worth the most per hour before the option: a strategy multiplier.
        *(make_task(f"{3001 + n}:0:2", duration_s=2 * HOUR, value=3.0) for n in range(10)),
        town_hall(),
        make_task("4001:0:1", duration_s=HOUR, requires=("1:0:10",)),
    )


def test_chain_s_is_the_longest_remaining_chain_with_the_task_itself() -> None:
    problem = make_problem(tasks=_work_bound_problem(), lanes={"builder": 1})
    path = critical_path(problem)
    assert path.chain_s["2001:0:2"] == 72 * HOUR
    assert path.chain_s["2001:0:3"] == 48 * HOUR
    assert path.chain_s["2001:0:4"] == 24 * HOUR
    assert path.chain_s["3001:0:2"] == 2 * HOUR
    assert path.chain_s["1:0:10"] == 5 * HOUR  # the target, without follower
    assert "4001:0:1" not in path.chain_s  # beyond the current level


def test_chain_s_follows_the_target_when_it_requires_the_task() -> None:
    tasks = (hero("2001:0:2", 24), town_hall(("2001:0:2",)))
    path = critical_path(make_problem(tasks=tasks, lanes={"builder": 1}))
    assert path.chain_s == {"2001:0:2": 29 * HOUR, "1:0:10": 5 * HOUR}


def test_under_a_work_bound_a_longer_remaining_chain_has_a_greater_ratio() -> None:
    problem = make_problem(tasks=_work_bound_problem(), lanes={"builder": 1})
    path = critical_path(problem)
    assert path.bound is not None and path.bound.kind == "work"
    assert path.bound.lane == "builder"

    raised = {task.id: task for task in prioritize_critical(problem).tasks}
    for longer in path.chain_s:
        for shorter in path.chain_s:
            if path.chain_s[longer] > path.chain_s[shorter]:
                assert ratio(raised[longer]) > ratio(raised[shorter]), (longer, shorter)
    # The first hero level goes before the short tasks a strategy valued up.
    assert ratio(raised["2001:0:2"]) > ratio(raised["3001:0:2"])
    # Values stay of the problem's order: at most twice the best ratio before the option.
    top = max(ratio(task) for task in problem.tasks)
    for name in path.chain_s:
        assert top < ratio(raised[name]) <= 2 * top
    # Beyond the current level: unchanged; only the values change.
    assert raised["4001:0:1"] == problem.tasks[-1]
    for before in problem.tasks:
        assert dataclasses.replace(raised[before.id], value=before.value) == before


def test_under_a_chain_bound_the_tasks_are_not_ordered_by_chain() -> None:
    """Three builders: the 72 h chain fixes the date, the short tasks keep their float boost."""
    problem = make_problem(tasks=_work_bound_problem(), lanes={"builder": 3})
    path = critical_path(problem)
    assert path.bound is not None and path.bound.kind == "chain"
    raised = {task.id: task for task in prioritize_critical(problem).tasks}
    total = sum(task.value for task in problem.tasks)
    # The chain's critical tasks keep the E24 boost, worth more than every value together.
    assert raised["2001:0:2"].value > total
