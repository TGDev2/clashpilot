"""Upper bound of the window model's objective, with the lane capacity priced (ADR-5).

Without its LP relaxation (profile `repro`) CP-SAT leaves the objective bound where propagation
puts it: every task at its best start, as if the lanes had no capacity. This module gives a second
bound that knows the capacity. Time is cut into buckets of `bucket` grid slots; in a bucket a lane
offers `capacity * bucket` slots minus what its busy spans take, and an option uses the slots of
its interval that fall in the bucket. For any price >= 0 per (lane, bucket),

    constant + sum(price * free slots) + sum over the tasks of max(0, best weight - priced use)

is at least the objective of every choice of at most one option per task that respects the
capacity (weak duality of the bucket relaxation), whatever the prices. They are the duals of that
relaxation, solved by GLOP and rounded to integers of the objective scale; the bound is then
computed here in exact integer arithmetic, so an inexact LP answer makes it looser, never wrong.

Pure: no I/O, no clock.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ortools.linear_solver.python import model_builder

_Row = tuple[str, int]  # lane, bucket index
_Priced = list[tuple[int, list[tuple[_Row, int]]]]  # per option: weight, slots used per row


@dataclass(frozen=True)
class Option:
    """One start of a task: the grid interval it occupies and its integer objective weight."""

    slot: int
    size: int
    weight: int


@dataclass(frozen=True)
class Lane:
    capacity: int
    busy: Sequence[tuple[int, int]]  # grid spans [low, high) already taken
    tasks: Sequence[Sequence[Option]]  # the options of each task of the lane


def _overlap(low: int, high: int, index: int, bucket: int) -> int:
    return max(0, min(high, (index + 1) * bucket) - max(low, index * bucket))


def _free(lane: Lane, index: int, bucket: int) -> int:
    taken = sum(_overlap(low, high, index, bucket) for low, high in lane.busy)
    return max(0, lane.capacity * bucket - taken)


def _prices(rows: Mapping[_Row, int], tasks: Sequence[_Priced], scale: int) -> dict[_Row, int]:
    """The capacity duals of the bucket relaxation, as integers of the scale; 0 without them."""
    solver = model_builder.Solver("GLOP")
    if not solver.solver_is_supported():
        return dict.fromkeys(rows, 0)
    model = model_builder.Model()  # type: ignore[no-untyped-call]  # its __init__ has no hint
    taken: list[model_builder.Variable] = []
    weights: list[float] = []
    users: dict[_Row, tuple[list[model_builder.Variable], list[float]]] = {}
    for options in tasks:
        once: list[model_builder.Variable] = []
        for weight, uses in options:
            if weight <= 0:  # the relaxation never takes it
                continue
            x = model.new_num_var(0.0, 1.0, "")
            once.append(x)
            taken.append(x)
            weights.append(weight / scale)
            for row, used in uses:
                variables, slots = users.setdefault(row, ([], []))
                variables.append(x)
                slots.append(float(used))
        if once:
            model.add_linear_constraint(model_builder.LinearExpr.sum(once), 0.0, 1.0)
    # A row is written in one call: adding its terms one by one searches it each time.
    capacity = {
        row: model.add_linear_constraint(
            model_builder.LinearExpr.weighted_sum(variables, slots), 0.0, float(rows[row])
        )
        for row, (variables, slots) in users.items()
    }
    model.maximize(model_builder.LinearExpr.weighted_sum(taken, weights))
    if solver.solve(model) != model_builder.SolveStatus.OPTIMAL:
        return dict.fromkeys(rows, 0)
    prices = dict.fromkeys(rows, 0)
    for row, line in capacity.items():
        prices[row] = max(0, round(float(solver.dual_value(line)) * scale))
    return prices


def priced_bound(lanes: Mapping[str, Lane], constant: int, scale: int, bucket: int) -> int:
    """At least `constant` plus the weights of any choice of options the lanes can hold.

    A choice takes at most one option per task, and in every grid slot a lane holds at most
    `capacity` intervals, its busy spans included. `scale` only turns the weights into the
    numbers GLOP reads.
    """
    rows: dict[_Row, int] = {}
    tasks: list[_Priced] = []
    for name, lane in sorted(lanes.items()):
        for options in lane.tasks:
            priced: _Priced = []
            for option in options:
                end = option.slot + option.size
                uses = [
                    ((name, index), _overlap(option.slot, end, index, bucket))
                    for index in range(option.slot // bucket, (end - 1) // bucket + 1)
                ]
                for row, _ in uses:
                    if row not in rows:
                        rows[row] = _free(lane, row[1], bucket)
                priced.append((option.weight, uses))
            tasks.append(priced)
    prices = _prices(rows, tasks, scale)
    bound = constant + sum(prices[row] * free for row, free in rows.items())
    for priced in tasks:
        reduced = (
            weight - sum(prices[row] * used for row, used in uses) for weight, uses in priced
        )
        bound += max(0, max(reduced, default=0))
    return bound
