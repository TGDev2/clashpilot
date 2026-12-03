"""Unit tests of the on-demand resource mode (E34, ADR-F1): sessions, the planning ledger, the
CP-SAT cap, the digest of a tracked problem and the compiled resource model."""

from __future__ import annotations

import dataclasses
import hashlib
from typing import Any

from clashpilot.planning.farm import farm_targets, session
from clashpilot.planning.heuristics.baseline import Ledger
from clashpilot.planning.model import ResourceModel
from clashpilot.planning.objective import Objective
from clashpilot.planning.registry import PlannerConfig
from clashpilot.planning.service import DEFAULT_OBJECTIVE, canonical_json, input_hash
from clashpilot.planning.simulate import SCALE, simulate
from clashpilot.planning.solver.cpsat import CpSatPlanner
from support.problems import DAY, HOUR, NOW, make_calendar, make_problem, make_task

GOLD_CAP = ResourceModel(
    initial={"gold": 999_999},
    cap={"gold": 1000},
    income_per_hour={"gold": 500},
    on_demand=frozenset({"gold"}),
)


def on_demand_problem(*costs: int) -> Any:
    tasks = tuple(
        make_task(f"{index + 1}:0:1", cost={"gold": cost}, value=1.0)
        for index, cost in enumerate(costs)
    )
    return make_problem(tasks=tasks, lanes={"builder": 2}, resources=GOLD_CAP)


# --------------------------------------------------------------------------- sessions


def test_the_session_holding_now_ends_at_the_next_sleep() -> None:
    calendar = make_calendar(sleep=[(NOW + 10 * HOUR, NOW + 18 * HOUR)])
    assert session(calendar, NOW, NOW + DAY) == (NOW, NOW + 10 * HOUR)


def test_asleep_the_session_is_the_next_one() -> None:
    calendar = make_calendar(
        sleep=[(NOW - HOUR, NOW + 2 * HOUR), (NOW + 20 * HOUR, NOW + 30 * HOUR)]
    )
    assert session(calendar, NOW, NOW + 2 * DAY) == (NOW + 2 * HOUR, NOW + 20 * HOUR)


def test_an_absence_also_ends_the_session_and_an_open_one_ends_at_until() -> None:
    absent = make_calendar(absence=[(NOW + 3 * HOUR, NOW + 5 * HOUR)])
    assert session(absent, NOW, NOW + DAY) == (NOW, NOW + 3 * HOUR)
    assert session(make_calendar(), NOW, NOW + DAY) == (NOW, NOW + DAY)


def test_farm_targets_list_the_planned_starts_of_the_session_and_sum_them() -> None:
    calendar = make_calendar(sleep=[(NOW + 10 * HOUR, NOW + 18 * HOUR)])
    rows = [
        {"task_id": "2:0:1", "name": "B", "start": NOW + HOUR, "status": "planned"},
        {"task_id": "1:0:1", "name": "A", "start": NOW, "status": "planned"},
        {"task_id": "3:0:1", "name": "C", "start": NOW + 18 * HOUR, "status": "planned"},
        {"task_id": "4:0:1", "name": "D", "start": NOW - HOUR, "status": "frozen"},
    ]
    costs = {"1:0:1": {"gold": 100}, "2:0:1": {"gold": 50, "elixir": 7}, "3:0:1": {"gold": 9}}
    targets = farm_targets(rows, costs, calendar, NOW)
    assert targets["session_end"] == NOW + 10 * HOUR
    assert [p["task_id"] for p in targets["payments"]] == ["1:0:1", "2:0:1"]
    assert targets["payments"][1] == {
        "task_id": "2:0:1",
        "name": "B",
        "at": NOW + HOUR,
        "cost": {"gold": 50, "elixir": 7},
    }
    assert targets["totals"] == {"gold": 150, "elixir": 7}


# --------------------------------------------------------------------------- planning ledger


def test_the_ledger_reads_no_stock_and_only_the_cap_of_one_instant_on_demand() -> None:
    ledger = Ledger(on_demand_problem(600, 600, 1500))
    assert ledger.stock["gold"] == 0
    assert ledger.affordable({"gold": 1000}, NOW)
    assert not ledger.affordable({"gold": 1001}, NOW)
    assert ledger.fundable_at({"gold": 1500}, NOW) is None

    ledger.pay({"gold": 600}, NOW)
    copy = ledger.clone()
    assert not ledger.affordable({"gold": 600}, NOW)
    assert ledger.fundable_at({"gold": 600}, NOW) == NOW + 1
    assert ledger.affordable({"gold": 600}, NOW + 1)
    # The clone keeps what was paid at its instant, then forgets it once later.
    assert not copy.affordable({"gold": 600}, NOW)
    copy.advance(NOW + 1)
    assert copy.affordable({"gold": 1000}, NOW + 1)
    assert copy.stock["gold"] == 0


def test_a_tracked_ledger_is_unchanged() -> None:
    tracked = dataclasses.replace(GOLD_CAP, on_demand=frozenset())
    ledger = Ledger(make_problem(resources=tracked))
    assert ledger.stock["gold"] == 1000 * SCALE
    assert ledger.fundable_at({"gold": 1000}, NOW) == NOW
    ledger.pay({"gold": 1000}, NOW)
    assert ledger.fundable_at({"gold": 500}, NOW) == NOW + HOUR


# --------------------------------------------------------------------------- CP-SAT


def test_cpsat_pays_at_most_the_cap_per_instant_on_demand() -> None:
    problem = on_demand_problem(600, 600)
    config = PlannerConfig(profile="repro", solver_max_deterministic_time=2.0)
    plan = CpSatPlanner().solve(problem, Objective(value=1.0, idle=0.1), config)
    sim = simulate(problem, plan)
    assert sim.valid, sim.violations
    assert "solver_invalid_plan" not in plan.warnings
    starts = [a.start for a in plan.assignments]
    assert len(starts) == 2 and len(set(starts)) == 2, plan.assignments
    assert all(lost == 0 for lost in sim.metrics.spill.values())


# --------------------------------------------------------------------------- digest


def test_the_digest_of_a_tracked_problem_ignores_the_new_field() -> None:
    problem = make_problem()
    document = {
        "problem": dataclasses.asdict(problem),
        "objective": dataclasses.asdict(DEFAULT_OBJECTIVE),
        "engine": "rollout",
        "profile": "repro",
        "seed": 42,
    }
    del document["problem"]["resources"]["on_demand"]
    before = hashlib.sha256(canonical_json(document).encode("utf-8")).hexdigest()
    assert input_hash(problem, DEFAULT_OBJECTIVE, "rollout", "repro", 42) == before

    on_demand = dataclasses.replace(
        problem, resources=dataclasses.replace(problem.resources, on_demand=frozenset({"gold"}))
    )
    digest = input_hash(on_demand, DEFAULT_OBJECTIVE, "rollout", "repro", 42)
    assert digest != before
    assert digest != input_hash(
        on_demand, DEFAULT_OBJECTIVE, "rollout", "repro", 42, farm_mode="on_demand"
    )
