"""Acceptance tests for E34: the "I farm what it takes" resource mode (SPEC ADR-F1). Frozen with
the task.

`POST /api/villages/{village_id}/plans` takes `farm_mode`: `"tracked"` (default, today's
behaviour) or `"on_demand"`. Under `"on_demand"` no resource ever runs short: the plan assumes
that the player farms each payment in time. The one limit kept is the storage: the payments of one
instant never exceed the capacity (`cap`) of a resource. No spill is counted, no `no_farm_rate`
warning is given, the typed stock and income are ignored and the reliability does not drop for a
missing stock.

Shapes that the task text leaves open are fixed here:

- `ResourceModel` (planning/model.py) takes `on_demand`, a set of resource names (keyword, empty
  `frozenset()` by default). A plan compiled under `"on_demand"` marks at least every resource its
  tasks consume; under `"tracked"` the set is empty.
- `simulate` reports an on-demand payment over the cap as the violation code `cap_exceeded`, with
  `at` = the instant of the payments and the resource name in `detail`; on those resources it
  never reports `insufficient_funds` and their `metrics.spill` is 0.
- The caps stay those of the compiled problem: the storage of the export, or `storage_override` of
  the manual input when typed (it is neither a stock nor an income).
- `PlanOut` (the `POST plans` answer and `GET plans/latest`) carries `farm_mode`; the stored params
  (`plans.params`) carry the key; `PlanParams.from_json` of a document without it gives
  `"tracked"`, and so does `GET plans/latest` of a plan whose params and body lack it.
- "the reliability is not lowered by the missing stock": the `reliability.factors` of the
  `recommendations/now` actions hold no resource factor (`estimated_resource`, `stale_resource`,
  `aging_resource`); the fictional pack still gives `fictional_pack`.
- "no task waits for funds" (`waiting_tasks` below): every task of the problem is planned, and each
  assignment starts at the first instant where the player can act (`next_can_act`) at or after the
  latest of `now`, the end of its requirements and the end of the previous job on its lane slot.
- `recommendations/now` carries `farm_targets`: `null` for a `"tracked"` plan; for an
  `"on_demand"` plan `{session_end, totals, payments}`. The session is the window where the player
  can act (`calendar.can_act`) that holds the clock, or the next one when the clock is outside
  any; `session_end` is the first instant after it where the player cannot act. `payments` lists
  every planned assignment starting in `[clock, session_end)` as `{task_id, name, at, cost}`, `at` =
  its start, `cost` = its effective cost at that start (`{resource: amount}`, modifiers applied);
  `totals` sums those costs per resource. Order: free (compared sorted by `(at, task_id)`).
- Each `start` action of an `"on_demand"` plan carries `cost`, its effective cost at its start.
- "today's assignments" are those the code gave before the option existed (`TODAY_*` below).

Every API test runs engine `rollout`, profile `repro`, on the fictional pack
`backend/tests/fixtures/packs/fictional_pack_critical.json` and the export
`backend/tests/fixtures/exports/fictional_export_critical.json` (exported one hour before `NOW` =
2026-11-27T08:00:00Z, five builders from the huts, no storage item so no cap). With the small
typed stock `SMALL` and no income, today's plan starts three tasks and leaves the other eight
unplanned while three builders stand idle: the village the "on_demand" mode must unblock.
"""

from __future__ import annotations

import dataclasses
import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import clashpilot.planning  # noqa: F401  (registers the engines)
from clashpilot.api.app import create_app
from clashpilot.planning.model import (
    Assignment,
    Plan,
    Policy,
    Problem,
    Proof,
    ResourceModel,
    Task,
)
from clashpilot.planning.objective import Objective
from clashpilot.planning.registry import PLANNERS, PlannerConfig
from clashpilot.planning.simulate import calendar_bounds, next_can_act, simulate
from clashpilot.schedule.expand import AvailabilityCalendar
from clashpilot.settings import Settings

HOUR = 3600
DAY = 24 * HOUR

BACKEND = Path(__file__).resolve().parents[2]
FIXTURES = BACKEND / "tests" / "fixtures"
CRITICAL_PACK = FIXTURES / "packs" / "fictional_pack_critical.json"
CRITICAL_EXPORT = FIXTURES / "exports" / "fictional_export_critical.json"

NOW = 1_795_766_400  # 2026-11-27T08:00:00Z
EXPORTED_AT = NOW - HOUR
VILLAGE = "FICTIFCRIT"

TOWN_HALL = 9200001
HERO = 9200004
BALLISTA = 9200005
CATAPULT = 9200006


def task(data_id: int, level: int) -> str:
    return f"{data_id}:0:{level}"


ENGINE = {"engine": "rollout", "profile": "repro"}
ON_DEMAND = {**ENGINE, "farm_mode": "on_demand"}
TRACKED = {**ENGINE, "farm_mode": "tracked"}
RESOURCE_FACTORS = {"estimated_resource", "stale_resource", "aging_resource"}

# Daily sleep 22:00 -> 07:00 UTC: at NOW (08:00) the player is awake until 22:00.
SLEEP = [{"weekday": None, "start": "22:00", "end": "07:00", "kind": "sleep"}]
AWAKE_SESSION_END = NOW + 14 * HOUR  # 22:00 the same day
ASLEEP_CLOCK = NOW + 15 * HOUR  # 23:00: asleep
ASLEEP_SESSION_START = NOW + 23 * HOUR  # 07:00 the next day
ASLEEP_SESSION_END = NOW + 38 * HOUR  # 22:00 the next day

# (task_id, lane, lane_slot, start - now, end - now, status) given by the code before E34.
Row = tuple[str, str, int, int, int, str]
TODAY_SMALL: list[Row] = [
    ("9200004:0:2", "builder", 0, 0, 518400, "planned"),
    ("9200005:0:2", "builder", 1, 0, 86400, "planned"),
    ("9200007:0:2", "lab", 0, 0, 86400, "planned"),
]
TODAY_PLENTIFUL: list[Row] = [
    ("9200001:0:2", "builder", 0, 0, 172800, "planned"),
    ("9200003:0:2", "builder", 0, 172800, 259200, "planned"),
    ("9200004:0:2", "builder", 1, 0, 518400, "planned"),
    ("9200004:0:3", "builder", 0, 518400, 1123200, "planned"),
    ("9200004:0:4", "builder", 0, 1123200, 1814400, "planned"),
    ("9200004:0:5", "builder", 0, 1814400, 2592000, "planned"),
    ("9200005:0:2", "builder", 2, 0, 86400, "planned"),
    ("9200006:0:2", "builder", 3, 0, 86401, "planned"),
    ("9200007:0:2", "lab", 0, 86400, 172800, "planned"),
    ("9200007:0:3", "lab", 0, 172800, 345600, "planned"),
    ("9200008:0:2", "lab", 0, 0, 86400, "planned"),
]


# --------------------------------------------------------------------------- fixture documents


def pack_doc() -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(CRITICAL_PACK.read_text(encoding="utf-8"))
    return loaded


def export_doc() -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(CRITICAL_EXPORT.read_text(encoding="utf-8"))
    doc["timestamp"] = EXPORTED_AT
    return doc


def stock(value: int) -> dict[str, Any]:
    return {"value": value, "status": "confirmed", "as_of": NOW}


# Enough for three tasks, no farm rate: today's plan stops there.
SMALL: dict[str, Any] = {
    "resources": {"gold": stock(1000), "elixir": stock(600), "dark_elixir": stock(200)}
}
PLENTIFUL: dict[str, Any] = {
    "resources": {name: stock(10**9) for name in ("gold", "elixir", "dark_elixir")}
}


def profile_doc(weekly: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    return {
        "tz": "UTC",
        "weekly": [dict(window) for window in weekly],
        "exceptions": [],
        "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
    }


def modifier(start: int, end: int, *, cost_pct: int) -> dict[str, Any]:
    return {
        "label": "Promo fictive",
        "start": start,
        "end": end,
        "lane": "builder",
        "duration_pct": 100,
        "cost_pct": cost_pct,
    }


# --------------------------------------------------------------------------- HTTP fixture


class Clock:
    def __init__(self, now: int) -> None:
        self.now = now

    def __call__(self) -> int:
        return self.now


@dataclasses.dataclass
class Village:
    client: TestClient
    clock: Clock
    data_dir: Path


def ok(response: Any, *codes: int) -> Any:
    assert response.status_code in (codes or (200,)), response.text
    return response.json()


def village(
    tmp_path: Path,
    *,
    manual: Mapping[str, Any] | None = None,
    weekly: Sequence[Mapping[str, Any]] = (),
    clock: int = NOW,
) -> Village:
    """The fixture village; `manual` None = no manual input at all (no stock, no income)."""
    timer = Clock(clock)
    settings = Settings(data_dir=tmp_path, frontend_dist=tmp_path / "no-dist")
    v = Village(TestClient(create_app(settings, clock=timer)), timer, tmp_path)
    pack = pack_doc()
    ok(v.client.post("/api/gamedata/packs", json=pack), 200, 201)
    ok(v.client.put(f"/api/gamedata/packs/{pack['pack_id']}/active"))
    ok(
        v.client.post(
            "/api/villages/import",
            content=json.dumps(export_doc()).encode("utf-8"),
            headers={"content-type": "application/json"},
        ),
        200,
        201,
    )
    ok(v.client.put(f"/api/villages/{VILLAGE}/schedule", json=profile_doc(weekly)))
    if manual is not None:
        ok(v.client.put(f"/api/villages/{VILLAGE}/manual", json=dict(manual)))
    return v


def post_plan(v: Village, body: Mapping[str, Any]) -> dict[str, Any]:
    plan: dict[str, Any] = ok(v.client.post(f"/api/villages/{VILLAGE}/plans", json=dict(body)), 201)
    return plan


def latest(v: Village) -> dict[str, Any]:
    plan: dict[str, Any] = ok(v.client.get(f"/api/villages/{VILLAGE}/plans/latest"))
    return plan


def recommendations(v: Village) -> dict[str, Any]:
    body: dict[str, Any] = ok(v.client.get(f"/api/villages/{VILLAGE}/recommendations/now"))
    return body


def stored_params(v: Village) -> dict[int, dict[str, Any]]:
    with sqlite3.connect(v.data_dir / "clashpilot.db") as connection:
        return {
            plan_id: json.loads(text)
            for plan_id, text in connection.execute("SELECT plan_id, params FROM plans")
        }


def rows(plan: Mapping[str, Any]) -> list[Row]:
    return sorted(
        (
            a["task_id"],
            a["lane"],
            a["lane_slot"],
            a["start"] - plan["now"],
            a["end"] - plan["now"],
            a["status"],
        )
        for a in plan["assignments"]
    )


# --------------------------------------------------------------------------- engine spy


@dataclasses.dataclass
class Call:
    problem: Problem
    objective: Objective
    plan: Plan


class Spy:
    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.calls: list[Call] = []

    def solve(
        self, problem: Problem, objective: Objective, config: Any, reference: Plan | None = None
    ) -> Plan:
        plan: Plan = self.inner.solve(problem, objective, config, reference)
        self.calls.append(Call(problem, objective, plan))
        return plan


@contextmanager
def spying(key: str = "rollout") -> Iterator[Spy]:
    inner = PLANNERS[key]
    spy = Spy(inner)
    PLANNERS[key] = spy
    try:
        yield spy
    finally:
        PLANNERS[key] = inner


def consumed(problem: Problem) -> set[str]:
    return {name for t in problem.tasks for name, amount in t.cost.items() if amount > 0}


def on_demand_of(problem: Problem) -> set[str]:
    return set(getattr(problem.resources, "on_demand", frozenset()))


# --------------------------------------------------------------------------- checks


def waiting_tasks(problem: Problem, plan: Plan) -> tuple[list[tuple[str, int, int]], list[str]]:
    """`(late, unplanned)`: `late` lists `(task_id, start, earliest)` for each assignment that
    does not start at the first instant the player can act at or after the latest of `now`, the
    end of its requirements and the end of the previous job on its lane slot; `unplanned` lists
    the tasks of the problem the plan leaves out."""
    calendar = problem.calendar
    bounds = calendar_bounds(calendar)
    ends = {job.task_id: job.end for job in problem.frozen}
    ends.update({a.task_id: a.end for a in plan.assignments})
    tasks = {t.id: t for t in problem.tasks}
    slot_free: dict[tuple[str, int], int] = {}
    for job in problem.frozen:
        if not job.extra:
            key = (job.lane, job.lane_slot)
            slot_free[key] = max(slot_free.get(key, problem.now), job.end)
    late: list[tuple[str, int, int]] = []
    for a in sorted(plan.assignments, key=lambda a: (a.start, a.lane, a.lane_slot)):
        ready = max(
            [problem.now, slot_free.get((a.lane, a.lane_slot), problem.now)]
            + [ends.get(name, problem.now) for name in tasks[a.task_id].requires]
        )
        earliest = next_can_act(calendar, bounds, ready)
        if a.start != earliest:
            late.append((a.task_id, a.start, earliest))
        slot_free[(a.lane, a.lane_slot)] = a.end
    unplanned = sorted(set(tasks) - {a.task_id for a in plan.assignments})
    return late, unplanned


def scaled_up(amount: int, pct: int) -> int:
    return -(-amount * pct // 100)


def pack_cost(data_id: int, level: int) -> dict[str, int]:
    for row in pack_doc()["levels"]:
        if row["data_id"] == data_id and row["level"] == level:
            return dict(row["cost"])
    raise AssertionError(f"no pack row {data_id} level {level}")


def cost_at(task_id: str, lane: str, start: int, modifiers: Sequence[Mapping[str, Any]]) -> Any:
    """Effective cost of `task_id` started at `start` under the fixture's manual modifiers."""
    data_id, _, level = (int(part) for part in task_id.split(":"))
    cost = pack_cost(data_id, level)
    for m in modifiers:
        if m["lane"] == lane and m["start"] <= start < m["end"]:
            cost = {name: scaled_up(amount, m["cost_pct"]) for name, amount in cost.items()}
    return cost


def expected_targets(
    plan: Mapping[str, Any], clock: int, session_end: int, modifiers: Sequence[Mapping[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    payments = [
        {
            "task_id": a["task_id"],
            "name": a["name"],
            "at": a["start"],
            "cost": cost_at(a["task_id"], a["lane"], a["start"], modifiers),
        }
        for a in plan["assignments"]
        if a["status"] == "planned" and clock <= a["start"] < session_end
    ]
    totals: dict[str, int] = defaultdict(int)
    for payment in payments:
        for name, amount in payment["cost"].items():
            totals[name] += amount
    return sorted(payments, key=lambda p: (p["at"], p["task_id"])), dict(totals)


def positive(mapping: Mapping[str, int]) -> dict[str, int]:
    return {name: amount for name, amount in mapping.items() if amount}


# --------------------------------------------------------------------------- criterion 1


def test_post_plans_accepts_farm_mode_with_tracked_by_default_and_echoes_it(
    tmp_path: Path,
) -> None:
    v = village(tmp_path, manual=SMALL)

    absent = post_plan(v, ENGINE)
    assert absent["farm_mode"] == "tracked"
    assert latest(v)["farm_mode"] == "tracked"
    tracked = post_plan(v, TRACKED)
    assert tracked["farm_mode"] == "tracked"
    on_demand = post_plan(v, ON_DEMAND)
    assert on_demand["farm_mode"] == "on_demand"
    stored = latest(v)
    assert stored["plan_id"] == on_demand["plan_id"]
    assert stored["farm_mode"] == "on_demand"

    params = stored_params(v)
    assert params[absent["plan_id"]]["farm_mode"] == "tracked"
    assert params[tracked["plan_id"]]["farm_mode"] == "tracked"
    assert params[on_demand["plan_id"]]["farm_mode"] == "on_demand"


@pytest.mark.parametrize("value", ["unlimited", "", "ON_DEMAND", None, 1])
def test_another_farm_mode_is_refused_with_invalid_request(tmp_path: Path, value: Any) -> None:
    v = village(tmp_path, manual=SMALL)
    before = len(stored_params(v))
    response = v.client.post(f"/api/villages/{VILLAGE}/plans", json={**ENGINE, "farm_mode": value})
    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == "invalid_request"
    assert len(stored_params(v)) == before
    # Both values are accepted.
    post_plan(v, TRACKED)
    post_plan(v, ON_DEMAND)


def test_the_compiled_problem_marks_the_consumed_resources_only_under_on_demand(
    tmp_path: Path,
) -> None:
    v = village(tmp_path, manual=SMALL)
    with spying() as spy:
        post_plan(v, ENGINE)
        post_plan(v, TRACKED)
        post_plan(v, ON_DEMAND)
    absent, tracked, on_demand = spy.calls
    assert on_demand_of(absent.problem) == set()
    assert on_demand_of(tracked.problem) == set()
    assert consumed(on_demand.problem) == {"gold", "elixir", "dark_elixir"}
    assert on_demand_of(on_demand.problem) >= consumed(on_demand.problem)


def test_plan_params_without_farm_mode_read_back_as_tracked() -> None:
    from clashpilot.planning.service import PlanParams

    old = {"horizon_days": 90, "engine": "rollout", "profile": "repro"}
    assert PlanParams.from_json(old).farm_mode == "tracked"
    assert PlanParams.from_json({**old, "farm_mode": "on_demand"}).farm_mode == "on_demand"
    assert PlanParams.from_json({**old, "farm_mode": "tracked"}).farm_mode == "tracked"


def test_a_plan_stored_without_farm_mode_reads_and_replans_as_tracked(tmp_path: Path) -> None:
    v = village(tmp_path, manual=SMALL)
    plan = post_plan(v, ON_DEMAND)

    # A plan stored before E34: neither its params nor its body has the key.
    with sqlite3.connect(v.data_dir / "clashpilot.db") as connection:
        params_text, body_text = connection.execute(
            "SELECT params, body FROM plans WHERE plan_id = ?", (plan["plan_id"],)
        ).fetchone()
        params, body = json.loads(params_text), json.loads(body_text)
        params.pop("farm_mode", None)
        body.pop("farm_mode", None)
        connection.execute(
            "UPDATE plans SET params = ?, body = ? WHERE plan_id = ?",
            (json.dumps(params), json.dumps(body), plan["plan_id"]),
        )

    assert latest(v)["farm_mode"] == "tracked"
    assert recommendations(v)["farm_targets"] is None

    with spying() as spy:
        event = {"type": "priority_changed", "objective": {"idle": 0.3}}
        answer = ok(
            v.client.post(f"/api/villages/{VILLAGE}/plans/{plan['plan_id']}/events", json=event)
        )
    replanned = latest(v)
    assert replanned["plan_id"] == answer["plan_id"] != plan["plan_id"]
    assert replanned["farm_mode"] == "tracked"
    assert stored_params(v)[replanned["plan_id"]]["farm_mode"] == "tracked"
    for call in spy.calls:
        assert on_demand_of(call.problem) == set()


def test_the_input_hash_changes_with_farm_mode(tmp_path: Path) -> None:
    v = village(tmp_path, manual=SMALL)
    absent = post_plan(v, ENGINE)["input_hash"]
    assert post_plan(v, TRACKED)["input_hash"] == absent
    on_demand = post_plan(v, ON_DEMAND)["input_hash"]
    assert on_demand != absent
    assert post_plan(v, ON_DEMAND)["input_hash"] == on_demand


def test_a_replanning_keeps_on_demand(tmp_path: Path) -> None:
    v = village(tmp_path)  # no manual input at all
    with spying() as spy:
        first = post_plan(v, ON_DEMAND)
        event = {"type": "priority_changed", "objective": {"idle": 0.3}}
        answer = ok(
            v.client.post(f"/api/villages/{VILLAGE}/plans/{first['plan_id']}/events", json=event)
        )
        assert len(spy.calls) == 2, "the replanning did not run the engine"
        call = spy.calls[-1]

    now = latest(v)
    assert now["plan_id"] == answer["plan_id"] != first["plan_id"]
    assert now["farm_mode"] == "on_demand"
    assert stored_params(v)[now["plan_id"]]["farm_mode"] == "on_demand"
    assert on_demand_of(call.problem) >= consumed(call.problem)
    assert consumed(call.problem)
    assert simulate(call.problem, call.plan).valid


def test_a_scenario_keeps_on_demand(tmp_path: Path) -> None:
    v = village(tmp_path)  # no manual input at all
    with spying() as spy:
        plan = post_plan(v, ON_DEMAND)
        scenario = ok(
            v.client.post(
                f"/api/villages/{VILLAGE}/scenarios",
                json={"name": "Copie", "overlays": [], **ENGINE},
            ),
            201,
        )
        assert len(spy.calls) == 2, "the scenario did not run the engine"
        call = spy.calls[-1]

    assert scenario["status"] == "ok", scenario
    assert on_demand_of(call.problem) >= consumed(call.problem)
    assert consumed(call.problem)
    late, unplanned = waiting_tasks(call.problem, call.plan)
    assert late == [] and unplanned == [], (late, unplanned)
    assert sorted(a["task_id"] for a in scenario["assignments"]) == sorted(
        a["task_id"] for a in plan["assignments"]
    )


# --------------------------------------------------------------------------- criterion 2


def test_on_demand_without_any_resource_input_plans_without_missing_input(
    tmp_path: Path,
) -> None:
    v = village(tmp_path)  # no manual input at all
    refused = v.client.post(f"/api/villages/{VILLAGE}/plans", json=TRACKED)
    assert refused.status_code == 409, refused.text
    assert refused.json()["detail"]["code"] == "missing_input"

    plan = post_plan(v, ON_DEMAND)
    assert plan["farm_mode"] == "on_demand"
    assert "no_farm_rate" not in plan["warnings"]
    assert "heuristic_invalid_plan" not in plan["warnings"]
    assert plan["assignments"]


def test_on_demand_without_stock_keeps_the_reliability_free_of_resource_factors(
    tmp_path: Path,
) -> None:
    v = village(tmp_path)  # no manual input at all
    post_plan(v, ON_DEMAND)
    body = recommendations(v)
    starts = [a for a in body["actions"] if a["action"] == "start"]
    assert starts, body["actions"]
    for action in body["actions"]:
        codes = {factor["code"] for factor in action["reliability"]["factors"]}
        assert not codes & RESOURCE_FACTORS, action["reliability"]
        assert codes <= {"fictional_pack"}, action["reliability"]


def test_on_demand_gives_no_no_farm_rate_warning_even_with_a_typed_stock(tmp_path: Path) -> None:
    v = village(tmp_path, manual=SMALL)
    assert "no_farm_rate" in post_plan(v, TRACKED)["warnings"]
    assert "no_farm_rate" not in post_plan(v, ON_DEMAND)["warnings"]


# --------------------------------------------------------------------------- criterion 3


def test_today_the_tracked_plan_without_income_leaves_builders_idle_for_lack_of_funds(
    tmp_path: Path,
) -> None:
    v = village(tmp_path, manual=SMALL)
    with spying() as spy:
        post_plan(v, TRACKED)
    call = spy.calls[-1]
    _, unplanned = waiting_tasks(call.problem, call.plan)
    # The town hall is ready at now (no requirement) and never planned, while builders are free.
    assert task(TOWN_HALL, 2) in unplanned, unplanned
    busy_at_now = [
        a for a in call.plan.assignments if a.lane == "builder" and a.start <= NOW < a.end
    ]
    assert len(busy_at_now) < call.problem.lanes["builder"]


@pytest.mark.parametrize(
    ("manual", "weekly", "clock"),
    [
        (SMALL, (), NOW),
        (None, (), NOW),
        (None, SLEEP, NOW),
        (SMALL, SLEEP, ASLEEP_CLOCK),
    ],
    ids=["typed-stock", "no-input", "sleep-awake", "sleep-asleep"],
)
def test_on_demand_starts_every_ready_task_without_waiting_for_funds(
    tmp_path: Path,
    manual: Mapping[str, Any] | None,
    weekly: Sequence[Mapping[str, Any]],
    clock: int,
) -> None:
    v = village(tmp_path, manual=manual, weekly=weekly, clock=clock)
    with spying() as spy:
        plan = post_plan(v, ON_DEMAND)
    call = spy.calls[-1]
    assert plan["now"] == clock
    sim = simulate(call.problem, call.plan)
    assert sim.valid, sim.violations
    assert "heuristic_invalid_plan" not in plan["warnings"]
    late, unplanned = waiting_tasks(call.problem, call.plan)
    assert unplanned == [], unplanned
    assert late == [], late
    # The answer is the engine's plan.
    assert sorted((a.task_id, a.start, a.end) for a in call.plan.assignments) == sorted(
        (a["task_id"], a["start"], a["end"])
        for a in plan["assignments"]
        if a["status"] == "planned"
    )
    if clock == ASLEEP_CLOCK:
        assert min(a.start for a in call.plan.assignments) == ASLEEP_SESSION_START


def test_on_demand_keeps_the_cap_of_one_instant(tmp_path: Path) -> None:
    """Gold capped at 2000: the ballista (1000) and the catapult (1500), both ready at now, cannot
    be paid at the same instant, and the town hall (9000) can never be paid."""
    v = village(tmp_path, manual={"storage_override": {"gold": 2000}})
    with spying() as spy:
        plan = post_plan(v, ON_DEMAND)
    call = spy.calls[-1]
    assert dict(call.problem.resources.cap).get("gold") == 2000
    sim = simulate(call.problem, call.plan)
    assert sim.valid, sim.violations
    assert "heuristic_invalid_plan" not in plan["warnings"]
    planned = {a["task_id"]: a for a in plan["assignments"] if a["status"] == "planned"}
    assert {task(BALLISTA, 2), task(CATAPULT, 2)} <= set(planned), sorted(planned)
    assert task(TOWN_HALL, 2) not in planned
    gold_at: dict[int, int] = defaultdict(int)
    for a in planned.values():
        gold_at[a["start"]] += cost_at(a["task_id"], a["lane"], a["start"], ()).get("gold", 0)
    assert max(gold_at.values()) <= 2000, dict(gold_at)


# --------------------------------------------------------------------------- criterion 4


def calendar() -> AvailabilityCalendar:
    return AvailabilityCalendar(tz="UTC", sleep=[], work=[], absence=[], available=[], preferred=[])


def gold_task(name: str, gold: int, duration_s: int = HOUR) -> Task:
    return Task(
        id=f"{name}:0:1",
        data_id=1,
        instance=0,
        to_level=1,
        lane="builder",
        duration_s=duration_s,
        cost={"gold": gold},
        requires=(),
        value=1.0,
        category="defense",
    )


T0 = 1_800_000_000
A = gold_task("1", 600)
B = gold_task("2", 600)
BIG = gold_task("3", 1500)
ELIXIR = dataclasses.replace(gold_task("4", 0), cost={"elixir": 10**9})


def problem(
    tasks: Sequence[Task], *, on_demand: frozenset[str], initial: int = 0, income: int = 0
) -> Problem:
    return Problem(
        now=T0,
        horizon_end=T0 + 2 * DAY,
        lanes={"builder": 2},
        tasks=tuple(tasks),
        frozen=(),
        resources=ResourceModel(
            initial={"gold": initial},
            cap={"gold": 1000},
            income_per_hour={"gold": income},
            on_demand=on_demand,
        ),
        calendar=calendar(),
        policy=Policy("progress"),
    )


def plan_of(*placed: tuple[Task, int, int]) -> Plan:
    return Plan(
        assignments=tuple(
            Assignment(t.id, t.lane, slot, start, start + t.duration_s) for t, slot, start in placed
        ),
        engine="test",
        proof=Proof("heuristic", 0.0),
    )


ON = frozenset({"gold", "elixir"})


def test_resource_model_has_no_on_demand_resource_by_default() -> None:
    model = ResourceModel(initial={}, cap={}, income_per_hour={})
    assert set(model.on_demand) == set()


def test_on_demand_payments_of_one_instant_over_the_cap_are_refused() -> None:
    result = simulate(problem([A, B], on_demand=ON), plan_of((A, 0, T0), (B, 1, T0)))
    assert not result.valid
    codes = [v.code for v in result.violations]
    assert "cap_exceeded" in codes, result.violations
    assert "insufficient_funds" not in codes, result.violations
    (over,) = [v for v in result.violations if v.code == "cap_exceeded"]
    assert over.at == T0
    assert "gold" in over.detail

    alone = simulate(problem([BIG], on_demand=ON), plan_of((BIG, 0, T0)))
    assert not alone.valid
    assert [v.code for v in alone.violations] == ["cap_exceeded"], alone.violations


def test_on_demand_payments_within_the_cap_need_no_stock_and_spill_nothing() -> None:
    # Empty stock, no income: each payment fits the cap on its own instant.
    spread = simulate(problem([A, B], on_demand=ON), plan_of((A, 0, T0), (B, 1, T0 + 1)))
    assert spread.valid, spread.violations
    assert spread.violations == ()
    # A resource without cap is never limited.
    free = simulate(problem([ELIXIR], on_demand=ON), plan_of((ELIXIR, 0, T0)))
    assert free.valid, free.violations

    # Full storage and an income: tracked loses the excess, on demand counts no spill.
    tracked = simulate(
        problem([A], on_demand=frozenset(), initial=1000, income=1000), plan_of((A, 0, T0))
    )
    assert tracked.metrics.spill.get("gold", 0) > 0
    on_demand = simulate(problem([A], on_demand=ON, initial=1000, income=1000), plan_of((A, 0, T0)))
    assert on_demand.valid, on_demand.violations
    assert all(lost == 0 for lost in on_demand.metrics.spill.values()), on_demand.metrics.spill


def test_without_on_demand_resources_the_verdicts_are_today_s() -> None:
    result = simulate(problem([A, B], on_demand=frozenset()), plan_of((A, 0, T0), (B, 1, T0)))
    assert not result.valid
    codes = {v.code for v in result.violations}
    assert codes == {"insufficient_funds"}, result.violations


def test_the_rollout_engine_follows_the_cap_of_one_instant_under_on_demand() -> None:
    """Two 600-gold tasks under a 1000 cap: never paid together; a 1500 one is never planned."""
    case = problem([A, B, BIG], on_demand=ON)
    plan = PLANNERS["rollout"].solve(
        case, Objective(value=1.0, idle=0.1), PlannerConfig(profile="repro")
    )
    sim = simulate(case, plan)
    assert sim.valid, sim.violations
    assert "heuristic_invalid_plan" not in plan.warnings
    starts = {a.task_id: a.start for a in plan.assignments}
    assert set(starts) == {A.id, B.id}, starts
    assert starts[A.id] != starts[B.id]


# --------------------------------------------------------------------------- criterion 5


@pytest.mark.parametrize("mode", [{}, {"farm_mode": "tracked"}], ids=["absent", "tracked"])
@pytest.mark.parametrize(
    ("manual", "today"),
    [(SMALL, TODAY_SMALL), (PLENTIFUL, TODAY_PLENTIFUL)],
    ids=["small-stock", "plentiful"],
)
def test_tracked_or_absent_gives_today_s_assignments(
    tmp_path: Path, manual: Mapping[str, Any], today: list[Row], mode: Mapping[str, Any]
) -> None:
    v = village(tmp_path, manual=manual)
    plan = post_plan(v, {**ENGINE, **mode})
    assert plan["now"] == NOW
    assert rows(plan) == today
    assert plan["farm_mode"] == "tracked"
    assert "no_farm_rate" in plan["warnings"]


# --------------------------------------------------------------------------- criterion 6


BUILDER_PROMO = [modifier(NOW - HOUR, NOW + HOUR, cost_pct=50)]


def test_each_start_action_of_an_on_demand_plan_carries_its_effective_cost(
    tmp_path: Path,
) -> None:
    v = village(tmp_path, manual={"events": BUILDER_PROMO}, weekly=SLEEP)
    post_plan(v, ON_DEMAND)
    body = recommendations(v)
    starts = [a for a in body["actions"] if a["action"] == "start"]
    assert starts, body["actions"]
    discounted = 0
    for action in starts:
        expected = cost_at(action["task_id"], action["lane"], action["at"], BUILDER_PROMO)
        assert positive(action["cost"]) == positive(expected), action
        data_id, _, level = (int(part) for part in action["task_id"].split(":"))
        if expected != pack_cost(data_id, level):
            discounted += 1
    # The promotion is active at now on the builders: their costs are halved.
    assert discounted > 0


def test_farm_targets_cover_the_current_session_when_awake(tmp_path: Path) -> None:
    v = village(tmp_path, manual={"events": BUILDER_PROMO}, weekly=SLEEP)
    plan = post_plan(v, ON_DEMAND)
    body = recommendations(v)
    targets = body["farm_targets"]
    assert targets is not None
    assert targets["session_end"] == AWAKE_SESSION_END
    payments, totals = expected_targets(plan, NOW, AWAKE_SESSION_END, BUILDER_PROMO)
    assert payments, plan["assignments"]
    got = sorted(targets["payments"], key=lambda p: (p["at"], p["task_id"]))
    assert [{**p, "cost": positive(p["cost"])} for p in got] == [
        {**p, "cost": positive(p["cost"])} for p in payments
    ]
    assert positive(targets["totals"]) == positive(totals)
    # The town hall is planned now, at half price.
    town_hall = [p for p in got if p["task_id"] == task(TOWN_HALL, 2)]
    assert town_hall and positive(town_hall[0]["cost"]) == {"gold": 4500}, got


def test_farm_targets_cover_the_next_session_when_asleep(tmp_path: Path) -> None:
    v = village(tmp_path, weekly=SLEEP, clock=ASLEEP_CLOCK)
    plan = post_plan(v, ON_DEMAND)
    body = recommendations(v)
    targets = body["farm_targets"]
    assert targets is not None
    assert targets["session_end"] == ASLEEP_SESSION_END
    payments, totals = expected_targets(plan, ASLEEP_CLOCK, ASLEEP_SESSION_END, ())
    assert payments, plan["assignments"]
    assert all(p["at"] >= ASLEEP_SESSION_START for p in payments)
    got = sorted(targets["payments"], key=lambda p: (p["at"], p["task_id"]))
    assert [{**p, "cost": positive(p["cost"])} for p in got] == [
        {**p, "cost": positive(p["cost"])} for p in payments
    ]
    assert positive(targets["totals"]) == positive(totals)
    # Every task ready at the wake-up is in the list: the five starts of 07:00.
    assert {p["task_id"] for p in got} >= {
        task(TOWN_HALL, 2),
        task(HERO, 2),
        task(BALLISTA, 2),
        task(CATAPULT, 2),
    }


def test_a_tracked_plan_gives_null_farm_targets(tmp_path: Path) -> None:
    v = village(tmp_path, manual=SMALL, weekly=SLEEP)
    post_plan(v, TRACKED)
    body = recommendations(v)
    assert "farm_targets" in body
    assert body["farm_targets"] is None


# --------------------------------------------------------------------------- criterion 7


def test_critical_path_and_town_hall_compare_accept_an_on_demand_plan(tmp_path: Path) -> None:
    v = village(tmp_path)  # no manual input at all
    post_plan(v, ON_DEMAND)
    path = ok(v.client.get(f"/api/villages/{VILLAGE}/critical-path"))
    assert path["target"] is not None
    assert path["target"]["data_id"] == TOWN_HALL

    compared = ok(v.client.post(f"/api/villages/{VILLAGE}/town-hall/compare", json=ENGINE))
    kinds = {option["kind"] for option in compared["options"]}
    assert "after" in kinds, compared["options"]
