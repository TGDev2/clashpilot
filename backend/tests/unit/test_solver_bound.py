"""Unit tests of the capacity bound of the solver (`planning/solver/bound.py`, solver-bound).

A bound that is too low would cut valid plans out of the proof: every test here compares it with
an optimum found another way (every choice listed, or the model solved to the end).
"""

from __future__ import annotations

import dataclasses
import itertools
import random

import pytest
from ortools.sat.python import cp_model

from clashpilot.planning.heuristics.rollout import RolloutPlanner
from clashpilot.planning.model import Goal
from clashpilot.planning.objective import Objective
from clashpilot.planning.solver import cpsat
from clashpilot.planning.solver.bound import Lane, Option, priced_bound
from support.instances import generate_problem
from support.problems import TEST_CONFIG

SCALE = 1000


def held(lane: Lane, chosen: list[Option]) -> bool:
    """Every grid slot of the lane holds at most `capacity` intervals, busy spans included."""
    spans = [*lane.busy, *((o.slot, o.slot + o.size) for o in chosen)]
    last = max((high for _, high in spans), default=0)
    return all(
        sum(1 for low, high in spans if low <= slot < high) <= lane.capacity for slot in range(last)
    )


def best_choice(lanes: dict[str, Lane], constant: int) -> int:
    """The largest objective over every choice of at most one option per task: all are listed."""
    total = constant
    for lane in lanes.values():
        best = 0
        for choice in itertools.product(*([None, *options] for options in lane.tasks)):
            chosen = [option for option in choice if option is not None]
            if held(lane, chosen):
                best = max(best, sum(option.weight for option in chosen))
        total += best
    return total


def free_choice(lanes: dict[str, Lane], constant: int) -> int:
    """Every task at its best option, as if the lanes had no capacity."""
    return constant + sum(
        max(0, max((o.weight for o in options), default=0))
        for lane in lanes.values()
        for options in lane.tasks
    )


def drawn_lanes(rng: random.Random) -> dict[str, Lane]:
    lanes = {}
    for name in ("builder", "lab")[: rng.randint(1, 2)]:
        tasks = [
            [
                Option(rng.randint(0, 12), rng.randint(1, 6), rng.randint(-2, 20) * SCALE)
                for _ in range(rng.randint(1, 4))
            ]
            for _ in range(rng.randint(1, 4))
        ]
        busy = [(low, low + rng.randint(1, 5)) for low in rng.sample(range(14), rng.randint(0, 2))]
        lanes[name] = Lane(capacity=rng.randint(1, 2), busy=busy, tasks=tasks)
    return lanes


@pytest.mark.parametrize(("bucket", "tightens"), [(1, True), (3, True), (4, True), (50, False)])
def test_the_bound_is_never_under_the_best_choice_nor_over_the_free_one(
    bucket: int, tightens: bool
) -> None:
    """A bucket of 50 slots holds every interval drawn here: its capacity never binds."""
    rng = random.Random(2106)
    tighter = 0
    for _ in range(150):
        lanes = drawn_lanes(rng)
        constant = rng.randint(-5, 5) * SCALE
        bound = priced_bound(lanes, constant, SCALE, bucket)
        assert bound >= best_choice(lanes, constant), lanes
        assert bound <= free_choice(lanes, constant), lanes
        tighter += bound < free_choice(lanes, constant)
    assert (tighter > 0) is tightens


def test_two_tasks_cannot_both_take_the_best_slot_of_a_single_place() -> None:
    task = [Option(0, 4, 10 * SCALE), Option(4, 4, 4 * SCALE)]
    lanes = {"lab": Lane(capacity=1, busy=[], tasks=[task, task])}
    assert free_choice(lanes, 0) == 20 * SCALE
    assert best_choice(lanes, 0) == 14 * SCALE
    assert priced_bound(lanes, 0, SCALE, 4) == 14 * SCALE


def test_a_busy_span_takes_its_place_out_of_the_bound() -> None:
    task = [Option(0, 4, 10 * SCALE), Option(4, 4, 3 * SCALE)]
    lanes = {"lab": Lane(capacity=1, busy=[(0, 4)], tasks=[task])}
    assert priced_bound(lanes, 7, SCALE, 4) == 3 * SCALE + 7


def test_without_a_weight_to_gain_the_bound_is_the_constant() -> None:
    lanes = {"lab": Lane(capacity=1, busy=[], tasks=[[Option(0, 2, 0), Option(3, 2, -5)]])}
    assert priced_bound(lanes, -42, SCALE, 4) == -42
    assert priced_bound({}, 9, SCALE, 4) == 9


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 6])
@pytest.mark.parametrize("goal", [0.0, 0.3])
def test_the_bound_of_a_window_model_is_never_under_its_solved_objective(
    seed: int, goal: float
) -> None:
    """With the login term, and with a goal on the last task when `goal` weighs."""
    problem = generate_problem(7, seed=seed, builders=2, days=2)
    problem = dataclasses.replace(problem, goal=Goal(frozenset({problem.tasks[-1].id})))
    objective = Objective(goal=goal)
    config = dataclasses.replace(TEST_CONFIG, solver_window_days=1, solver_grid_s=1800)
    starting = RolloutPlanner().solve(problem, objective, config)
    builder = cpsat._Builder(
        problem, objective, config, None, starting, cpsat.DEFAULT_MAX_CANDIDATES
    )
    model, variables = builder.build()
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = 42
    solver.parameters.max_deterministic_time = 30.0
    assert solver.solve(model) == cp_model.OPTIMAL
    assert builder.count > 0
    assert builder.capacity_bound(variables) >= round(solver.objective_value)
