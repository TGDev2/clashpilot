"""Guards of the C03 fix (no avoidable idle builder in strict mode), on the probe's instances.

The fix makes strict plans start a ready task instead of leaving a builder idle (the gap measure
of `test_strict_avoidable_idle_gap.py`, at most 900 s), and changes nothing else. Each test below
checks that the fix is there on the strict instance, then the guarantee that must hold with it:
- the strict rollout plan stays valid for `simulate` and never records more evaluations than
  `PlannerConfig.max_rollouts`;
- the same instances in progress mode give today's plans (digests taken before the fix);
- `DEFAULT_OBJECTIVE`, the fields of `Objective`, `strategies.json` and `PlannerConfig` stay as
  they are.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path

import pytest

import clashpilot.planning  # registers the engines; also locates strategies.json
from clashpilot.planning.model import INVALID_SCORE, Plan, Policy, Problem, ResourceModel
from clashpilot.planning.objective import Objective
from clashpilot.planning.registry import PLANNERS, PlannerConfig
from clashpilot.planning.service import DEFAULT_OBJECTIVE
from clashpilot.planning.simulate import simulate
from support.instances import generate_problem
from support.problems import TEST_CONFIG

TOLERATED_S = 900
STRATEGIES = Path(clashpilot.planning.__file__).parent / "strategies.json"
STRATEGIES_SHA256 = "503be85f5b2b6b0d06fcdefbe14e533014ff0d6acda2d43bcad386c1faa72cc9"

# sha256 of the sorted [task_id, lane, lane_slot, start, end] rows, taken before the fix.
PROGRESS_DIGESTS = {
    (1, "rollout"): "3064761deeca5313cbb50f0a3622c3f9ae3d63b875bcec05e05bed9d9ff0f015",
    (1, "auto"): "293de1e65fae572cafe691d6ea51ddcac8bf0403b318ce7315fdcb6e0ac2616c",
    (2, "rollout"): "a4fcf01050dd35df87025098c08239971abf9be9e80ef1d281b998a639b62756",
    (2, "auto"): "d2910278b9769f3899970f9081f3480f795b9a552c97689be15e6cae9f6e6caf",
}


def _problem(seed: int, mode: str) -> Problem:
    return dataclasses.replace(
        generate_problem(60, seed=seed, days=90, builders=2),
        policy=Policy(mode=mode),  # type: ignore[arg-type]
        resources=ResourceModel(
            initial={"gold": 10**9, "elixir": 10**9},
            cap={"gold": 10**10, "elixir": 10**10},
            income_per_hour={"gold": 0, "elixir": 0},
        ),
    )


def _worst_gap(problem: Problem, plan: Plan) -> int:
    """Longest wait of a free builder while the player can act and a later task of that builder
    is ready and would end awake (the measure of `test_strict_avoidable_idle_gap.py`)."""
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
    return worst


def _assert_fixed(problem: Problem, plan: Plan, engine: str, seed: int) -> None:
    worst = _worst_gap(problem, plan)
    assert worst <= TOLERATED_S, (
        f"AUDIT-C03 {engine} seed {seed}: strict fix absent, a builder waited "
        f"{worst / 3600:.1f} h while a ready task could start and end awake"
    )


def _strict_plan(engine: str, seed: int, config: PlannerConfig = TEST_CONFIG) -> Plan:
    problem = _problem(seed, "strict")
    plan = PLANNERS[engine].solve(problem, DEFAULT_OBJECTIVE, config)
    _assert_fixed(problem, plan, engine, seed)
    return plan


def _evaluations(plan: Plan) -> int:
    """Number of scored candidates recorded in the trace."""
    return sum(1 for d in plan.trace for c in d.candidates if c.score != INVALID_SCORE)


def _digest(plan: Plan) -> str:
    rows = sorted([a.task_id, a.lane, a.lane_slot, a.start, a.end] for a in plan.assignments)
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


@pytest.mark.parametrize("seed", [1, 2])
def test_fixed_strict_rollout_plan_is_valid_within_max_rollouts(seed: int) -> None:
    plan = _strict_plan("rollout", seed)
    result = simulate(_problem(seed, "strict"), plan)
    assert result.valid
    assert result.violations == ()
    assert 1 <= _evaluations(plan) <= TEST_CONFIG.max_rollouts


@pytest.mark.parametrize("budget", [10, 3])
@pytest.mark.parametrize("seed", [1, 2])
def test_strict_rollout_with_a_small_budget_is_valid_within_it(seed: int, budget: int) -> None:
    problem = _problem(seed, "strict")
    config = dataclasses.replace(TEST_CONFIG, max_rollouts=budget)
    plan = PLANNERS["rollout"].solve(problem, DEFAULT_OBJECTIVE, config)
    result = simulate(problem, plan)
    assert result.valid
    assert result.violations == ()
    assert 1 <= _evaluations(plan) <= budget


@pytest.mark.parametrize("engine", ["rollout", "auto"])
@pytest.mark.parametrize("seed", [1, 2])
def test_the_fix_leaves_progress_plans_unchanged(seed: int, engine: str) -> None:
    _strict_plan(engine, seed)
    plan = PLANNERS[engine].solve(_problem(seed, "progress"), DEFAULT_OBJECTIVE, TEST_CONFIG)
    assert _digest(plan) == PROGRESS_DIGESTS[(seed, engine)]


@pytest.mark.parametrize("seed", [1, 2])
def test_the_fix_keeps_objective_config_and_strategies(seed: int) -> None:
    _strict_plan("rollout", seed)
    expected = Objective(value=1.0, idle=0.1, night=0.2, logins=0.05, spill=0.1, preferred=0.1)
    assert expected == DEFAULT_OBJECTIVE
    assert tuple(field.name for field in dataclasses.fields(Objective)) == (
        "value",
        "goal",
        "idle",
        "night",
        "logins",
        "spill",
        "perturbation",
        "preferred",
    )
    assert {field.name: field.default for field in dataclasses.fields(PlannerConfig)} == {
        "profile": "fast",
        "seed": 42,
        "max_rollouts": 2000,
        "solver_window_days": 14,
        "solver_grid_s": 300,
        "solver_max_deterministic_time": 20.0,
        "solver_max_time_s": 60.0,
    }
    loaded = json.loads(STRATEGIES.read_text(encoding="utf-8"))
    canonical = json.dumps(loaded, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert hashlib.sha256(canonical.encode("utf-8")).hexdigest() == STRATEGIES_SHA256
