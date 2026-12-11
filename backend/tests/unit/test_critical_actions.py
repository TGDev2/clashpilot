"""Unit tests of the idle critical work (E25): the cases the HTTP exam does not reach."""

from __future__ import annotations

from clashpilot.planning.critical import ChainStopped, LaneStopped, critical_path, stopped_work
from clashpilot.planning.model import Assignment, FrozenJob
from support.problems import HOUR, NOW, make_problem, make_task

FIRST = make_task("2001:0:2", duration_s=10 * HOUR, tags=("hero",))
SECOND = make_task("2001:0:3", duration_s=20 * HOUR, requires=(FIRST.id,), tags=("hero",))
TOWN_HALL = make_task("1:0:10", duration_s=HOUR, tags=("town_hall",))


def planned(task_id: str, start: int, hours: int) -> Assignment:
    return Assignment(task_id, "builder", 0, start, start + hours * HOUR)


def test_the_next_task_of_a_chain_follows_the_assignments_the_plan_has_finished() -> None:
    problem = make_problem(tasks=(FIRST, SECOND, TOWN_HALL))
    path = critical_path(problem)
    plan = (planned(FIRST.id, NOW, 10), planned(SECOND.id, NOW + 12 * HOUR, 20))

    assert stopped_work(problem, path, plan, NOW + 9 * HOUR) == ()
    assert stopped_work(problem, path, plan, NOW + 10 * HOUR) == (
        ChainStopped(SECOND, NOW + 12 * HOUR, 2 * HOUR),
    )
    assert stopped_work(problem, path, plan, NOW + 40 * HOUR) == ()


def test_a_job_the_problem_runs_counts_even_when_the_plan_starts_it_later() -> None:
    # A newer export shows the first level launched ahead of the plan.
    running = FrozenJob(FIRST.id, "builder", 0, NOW - HOUR, NOW + 9 * HOUR)
    problem = make_problem(tasks=(SECOND, TOWN_HALL), frozen=(running,))
    plan = (planned(FIRST.id, NOW + 5 * HOUR, 10), planned(SECOND.id, NOW + 15 * HOUR, 20))

    assert stopped_work(problem, critical_path(problem), plan, NOW) == ()


def test_an_assignment_a_newer_export_shows_done_neither_runs_nor_blocks() -> None:
    # The plan still runs the first level; the problem holds it no more.
    problem = make_problem(tasks=(SECOND, TOWN_HALL))
    plan = (planned(FIRST.id, NOW, 10), planned(SECOND.id, NOW + 10 * HOUR, 20))

    assert stopped_work(problem, critical_path(problem), plan, NOW + HOUR) == (
        ChainStopped(SECOND, NOW + 10 * HOUR, 9 * HOUR),
    )


# The plan no longer reads resources: a ready task left out of the plan is no longer reached through
# HTTP (an unpaid upgrade did that). `planned_start` and `delay_s` are then null.


def test_a_stopped_chain_whose_next_task_is_not_planned_has_no_start_nor_delay() -> None:
    problem = make_problem(tasks=(FIRST, SECOND, TOWN_HALL))

    assert stopped_work(problem, critical_path(problem), (), NOW) == (
        ChainStopped(FIRST, None, None),
    )


def test_a_critical_lane_without_any_planned_task_is_stopped_once_one_is_ready() -> None:
    # Both researches wait for a running upgrade; the laboratory work (50 hours) ends after every
    # chain (hero 30 hours, longest research 42 hours): the lab is critical.
    done = NOW + 2 * HOUR
    running = FrozenJob("3001:0:2", "builder", 0, NOW - HOUR, done)
    research = tuple(
        make_task(
            f"{data_id}:0:2", lane="lab", duration_s=hours * HOUR, requires=(running.task_id,)
        )
        for data_id, hours in ((4001, 40), (4002, 10))
    )
    problem = make_problem(tasks=(FIRST, SECOND, TOWN_HALL, *research), frozen=(running,))
    path = critical_path(problem)
    assert path.critical_lanes == ("lab",)

    def lanes(now: int) -> list[LaneStopped]:
        found = stopped_work(problem, path, (), now)
        return [entry for entry in found if isinstance(entry, LaneStopped)]

    assert lanes(done - 1) == []  # the research waits for its requirement
    assert lanes(done) == [LaneStopped("lab", None, None)]
