"""Acceptance tests for T08: a time-only engine (SPEC 4.1, ADR-T1). Frozen with the task.

Guarantees:

- `clashpilot.planning.model` no longer exposes `Resource`, `ResourceModel` nor `FarmMode`; `Task`
  has no field `cost`; the fields of `Modifier` are exactly `start`, `end`, `lane`,
  `duration_pct`; `Problem` has no field `resources`.
- `SimResult` has exactly the fields `valid`, `violations`, `metrics`; `SimMetrics` has neither
  `spill` nor `income`; `clashpilot.planning.simulate` no longer exposes `effective_cost`; no plan
  gets the violation `insufficient_funds` nor `cap_exceeded`.
- Every other violation is still judged: `modified_frozen`, `unknown_task`, `duplicate_task`,
  `wrong_lane`, `duration_mismatch`, `past_start`, `hero_unavailable`,
  `start_outside_availability`, `end_in_sleep`, `idle_beyond_tolerance`, `precedence`,
  `lane_capacity`, `logins_exceeded`.
- `Objective` has no field `spill`; `GET /api/meta/strategies` returns no weight `spill`; a
  `priority_changed` event carrying a weight `spill` answers 422 `invalid_event`.
- On a problem the resources did not constrain, the plans of `baseline` and `rollout` do not
  change: the two `rollout` digests of `PROGRESS_DIGESTS`
  (`backend/tests/unit/test_strict_rollout_guards.py`) are unchanged, which that guard file
  checks itself, and `test_strict_avoidable_idle_gap.py` passes without a change of its
  thresholds.
- For `cpsat` and `auto`, on the instances of `test_strict_rollout_guards.py` in `progress` mode,
  the plan of each registered engine among them is accepted by `simulate`, and the simulated
  score of the `auto` plan is at least the one of the `rollout` plan of the same problem.
- Each engine registered in `PLANNERS` gives, on a problem of 20 tasks in strict mode with
  sleep, a plan `simulate` accepts, without the warning `heuristic_invalid_plan`,
  `solver_fallback` nor `solver_invalid_plan`.
- On a village whose every storage is at its last level of the pack, a level whose pack cost
  exceeds the storage capacity is left out with the reason `exceeds_storage`. That calculation
  lives in `clashpilot.planning.storage`, the only file of `clashpilot/planning` where the words
  `cost` and `costs` appear.
- Under the sweep rule of SPEC 6, the words `ledger`, `spill`, `income`, `stock`, `stocks`,
  `funds`, `fundable`, `affordable`, `farmed` and the sequence `on_demand` no longer appear in
  `backend/src/clashpilot/planning/`.

Readings fixed here:

- "exposes" reads the module attributes; "has the field" reads `dataclasses.fields`.
- Hand-built problems use the SPEC 4.1 fields only, as keywords: `Task(id, data_id, instance,
  to_level, lane, duration_s, requires, value, category, tags)` and `Problem(now, horizon_end,
  lanes, tasks, frozen, calendar, policy, modifiers, hero_blackouts)`. Before building one (or
  reading a seeded instance), a helper checks that the model is the time-only one, so that these
  tests name the missing model rather than fail on a constructor.
- "still judged": for each code, a hand-built plan that breaks that rule gets that code among its
  violations and is not valid; a plan that breaks no rule is valid. "the frozen simulator tests
  pass with the same expected values" is `test_simulator_acceptance.py` itself, not repeated here.
- "no plan gets `insufficient_funds` nor `cap_exceeded`": no plan judged in this file gets them,
  in particular a plan starting every task at `now` on one builder slot, on a problem compiled
  from a pack whose two upgrades cost more gold together than the village storage holds; the
  plan is judged (it breaks `lane_capacity`).
- "the instances of `test_strict_rollout_guards.py` in progress mode": `generate_problem(60,
  seed=s, days=90, builders=2)` of `backend/tests/support/instances.py`, seeds 1 and 2, with the
  policy `progress` and nothing else replaced. The engines get `DEFAULT_OBJECTIVE` of
  `clashpilot.planning.service` and `TEST_CONFIG` of `support/problems.py`, as that guard does.
  "simulated score" = `objective.score(simulate(problem, plan), DEFAULT_OBJECTIVE, problem)`. An
  engine among `cpsat` and `auto` that is not registered is skipped.
- "the plans of `baseline` and `rollout` do not change": `rollout` completes every candidate with
  the `baseline` policy, so its two digests stand for both. The digests are read from the guard
  module, never copied here; this file computes the same sha256 of the sorted `[task_id, lane,
  lane_slot, start, end]` rows of the `rollout` plan of that instance (with no resource left to
  replace). "without a change of its thresholds": `TOLERATED_S` of
  `test_strict_avoidable_idle_gap.py` stays at most 900 s (SPEC 6: a guarantee is never
  weakened). Both guard files also run in the verification on their own.
- "a problem of 20 tasks in strict mode with sleep": `generate_problem(20, seed=1, days=14,
  builders=2)` (a sleep window every night) with the policy `strict`.
- "a village whose every storage is at its last level": an invented pack with one gold storage
  (levels 1 and 2, at most one per town hall level), a town hall at its last level and the
  storage at level 2, compiled by `compile_problem` as the frozen E07 test calls it (six
  positional arguments, two builders typed). An upgrade costing 50 000 gold against 5 000 of
  storage is left out with `exceeds_storage`.
- "lives in `clashpilot.planning.storage`": the module imports, its source names `cost` or
  `costs`, and no other file of `clashpilot/planning` does.
- Sweep rule (SPEC 6): every file of `backend/src/clashpilot/planning/` (subfolders included,
  `__pycache__` aside) is split into words on any non-alphanumeric character, on `_` and on case
  changes (`stockTimeline` gives `stock`, `timeline`; `HTTPServer` gives `http`, `server`), case
  ignored; a forbidden word is a whole word, a forbidden sequence consecutive words.

The feature imports are local to the helpers, so that each guarantee fails on its own.
"""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import importlib
import importlib.util
import json
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from fastapi.testclient import TestClient

import clashpilot.planning  # registers the engines
from clashpilot.planning.registry import PLANNERS

HOUR = 3600
DAY = 24 * HOUR

BACKEND = Path(__file__).resolve().parents[2]
TESTS = BACKEND / "tests"
PLANNING = Path(clashpilot.planning.__file__).resolve().parent
GUARDS = TESTS / "unit" / "test_strict_rollout_guards.py"
IDLE_PROBE = TESTS / "unit" / "test_strict_avoidable_idle_gap.py"

NOW = int(datetime.datetime(2026, 6, 10, 8, 0, tzinfo=datetime.UTC).timestamp())

FUNDS_CODES = {"insufficient_funds", "cap_exceeded"}
ENGINE_WARNINGS = {"heuristic_invalid_plan", "solver_fallback", "solver_invalid_plan"}
FORBIDDEN_WORDS = (
    "ledger",
    "spill",
    "income",
    "stock",
    "stocks",
    "funds",
    "fundable",
    "affordable",
    "farmed",
)
FORBIDDEN_SEQUENCES = (("on", "demand"),)
COST_WORDS = ("cost", "costs")
ENGINES = sorted(PLANNERS)


# --------------------------------------------------------------------------- feature modules


def model() -> ModuleType:
    import clashpilot.planning.model as module

    return module


def simulator() -> ModuleType:
    import clashpilot.planning.simulate as module

    return module


def field_names(cls: Any) -> set[str]:
    return {field.name for field in dataclasses.fields(cls)}


def require_time_only_model() -> None:
    """The hand-built problems below exist only in the time-only model of SPEC 4.1."""
    m = model()
    assert "cost" not in field_names(m.Task), (
        "Task still has the field cost: the time-only model is absent"
    )
    assert "resources" not in field_names(m.Problem), (
        "Problem still has the field resources: the time-only model is absent"
    )


def put_tests_on_path() -> None:
    """`backend/tests` on the import path, so that `support` and the guard modules load."""
    if str(TESTS) not in sys.path:
        sys.path.insert(0, str(TESTS))


def load(path: Path, name: str) -> ModuleType:
    """A test module loaded from its path under its own name."""
    if name in sys.modules:
        return sys.modules[name]
    put_tests_on_path()
    assert path.is_file(), f"{path} is missing"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[name]
        raise
    return module


def planner_config() -> Any:
    put_tests_on_path()
    from support.problems import TEST_CONFIG

    return TEST_CONFIG


def default_objective() -> Any:
    from clashpilot.planning.service import DEFAULT_OBJECTIVE

    return DEFAULT_OBJECTIVE


def seeded(n_tasks: int, *, seed: int, days: int, mode: str) -> Any:
    """`generate_problem` of `support/instances.py` with the policy `mode`."""
    require_time_only_model()
    put_tests_on_path()
    from support.instances import generate_problem

    m = model()
    problem = generate_problem(n_tasks, seed=seed, days=days, builders=2)
    return dataclasses.replace(problem, policy=m.Policy(mode=mode))


def simulated_score(problem: Any, plan: Any) -> float:
    from clashpilot.planning.objective import score

    value: float = score(simulator().simulate(problem, plan), default_objective(), problem)
    return value


# --------------------------------------------------------------------------- hand-built problems


def task(
    task_id: str,
    *,
    lane: str = "builder",
    duration_s: int = 600,
    requires: Iterable[str] = (),
    tags: Iterable[str] = ("building",),
) -> Any:
    require_time_only_model()
    data_id, instance, to_level = (int(part) for part in task_id.split(":"))
    return model().Task(
        id=task_id,
        data_id=data_id,
        instance=instance,
        to_level=to_level,
        lane=lane,
        duration_s=duration_s,
        requires=tuple(requires),
        value=duration_s / HOUR,
        category="defense",
        tags=tuple(tags),
    )


def calendar(
    *,
    sleep: Sequence[tuple[int, int]] = (),
    absence: Sequence[tuple[int, int]] = (),
) -> Any:
    from clashpilot.schedule.expand import AvailabilityCalendar

    return AvailabilityCalendar(
        tz="UTC", sleep=list(sleep), work=[], absence=list(absence), available=[], preferred=[]
    )


def problem(
    *,
    tasks: Iterable[Any] = (),
    frozen: Iterable[Any] = (),
    lanes: Mapping[str, int] | None = None,
    cal: Any = None,
    mode: str = "progress",
    tolerance_s: int = 0,
    max_logins_per_day: int | None = None,
    hero_blackouts: Iterable[tuple[int, int]] = (),
) -> Any:
    require_time_only_model()
    m = model()
    return m.Problem(
        now=NOW,
        horizon_end=NOW + 2 * DAY,
        lanes=dict(lanes or {"builder": 1, "lab": 1}),
        tasks=tuple(tasks),
        frozen=tuple(frozen),
        calendar=cal if cal is not None else calendar(),
        policy=m.Policy(mode=mode, tolerance_s=tolerance_s, max_logins_per_day=max_logins_per_day),
        modifiers=(),
        hero_blackouts=tuple(hero_blackouts),
    )


def at(task_id: str, start: int, duration: int, *, lane: str = "builder", slot: int = 0) -> Any:
    return model().Assignment(
        task_id=task_id, lane=lane, lane_slot=slot, start=start, end=start + duration
    )


def plan(*assignments: Any) -> Any:
    m = model()
    return m.Plan(
        assignments=tuple(assignments),
        engine="test",
        proof=m.Proof(kind="heuristic", objective=0.0),
    )


def codes(result: Any) -> set[str]:
    return {str(violation.code) for violation in result.violations}


def judged(prob: Any, chosen: Any) -> Any:
    result = simulator().simulate(prob, chosen)
    found = codes(result)
    assert not found & FUNDS_CODES, f"a time-only plan got {sorted(found & FUNDS_CODES)}"
    return result


def assert_violates(prob: Any, chosen: Any, code: str) -> None:
    result = judged(prob, chosen)
    assert code in codes(result), f"expected {code}, got {sorted(codes(result))}"
    assert not result.valid


# --------------------------------------------------------------------------- model


def test_the_field_reader_sees_a_field_the_model_keeps() -> None:
    assert "duration_pct" in field_names(model().Modifier)
    assert "valid" in field_names(simulator().SimResult)


def test_the_model_exposes_no_resource_type() -> None:
    m = model()
    for name in ("Resource", "ResourceModel", "FarmMode"):
        assert not hasattr(m, name), f"clashpilot.planning.model still exposes {name}"


def test_a_task_has_no_cost() -> None:
    assert "cost" not in field_names(model().Task)


def test_a_modifier_only_changes_durations() -> None:
    assert field_names(model().Modifier) == {"start", "end", "lane", "duration_pct"}


def test_a_problem_has_no_resources() -> None:
    assert "resources" not in field_names(model().Problem)


# --------------------------------------------------------------------------- simulator


def test_a_simulation_result_is_valid_violations_and_metrics() -> None:
    assert field_names(simulator().SimResult) == {"valid", "violations", "metrics"}


def test_the_metrics_hold_neither_spill_nor_income() -> None:
    names = field_names(simulator().SimMetrics)
    assert "spill" not in names
    assert "income" not in names


def test_the_simulator_exposes_no_effective_cost() -> None:
    assert not hasattr(simulator(), "effective_cost")


def test_a_plan_breaking_no_rule_is_valid() -> None:
    prob = problem(tasks=(task("1:0:2"), task("2:0:2", requires=("1:0:2",))))
    result = judged(prob, plan(at("1:0:2", NOW, 600), at("2:0:2", NOW + 600, 600)))
    assert codes(result) == set()
    assert result.valid


def test_a_plan_may_not_move_a_frozen_job() -> None:
    m = model()
    running = m.FrozenJob(
        task_id="1:0:2", lane="builder", lane_slot=0, start=NOW - 600, end=NOW + 600
    )
    prob = problem(frozen=(running,))
    assert_violates(prob, plan(at("1:0:2", NOW + 1200, 600)), "modified_frozen")


def test_a_plan_may_not_name_an_unknown_task() -> None:
    prob = problem(tasks=(task("1:0:2"),))
    assert_violates(prob, plan(at("9:0:9", NOW, 600)), "unknown_task")


def test_a_plan_may_not_hold_a_task_twice() -> None:
    prob = problem(tasks=(task("1:0:2"),))
    assert_violates(
        prob, plan(at("1:0:2", NOW, 600), at("1:0:2", NOW + HOUR, 600)), "duplicate_task"
    )


def test_a_task_runs_on_its_own_lane() -> None:
    prob = problem(tasks=(task("1:0:2"),))
    assert_violates(prob, plan(at("1:0:2", NOW, 600, lane="lab")), "wrong_lane")


def test_an_end_must_follow_the_duration() -> None:
    prob = problem(tasks=(task("1:0:2"),))
    assert_violates(prob, plan(at("1:0:2", NOW, 601)), "duration_mismatch")


def test_a_start_may_not_be_in_the_past() -> None:
    prob = problem(tasks=(task("1:0:2"),))
    assert_violates(prob, plan(at("1:0:2", NOW - 600, 600)), "past_start")


def test_a_hero_does_not_upgrade_during_a_blackout() -> None:
    hero = task("3:0:2", lane="lab", duration_s=HOUR, tags=("hero",))
    prob = problem(tasks=(hero,), hero_blackouts=((NOW, NOW + DAY),))
    assert_violates(prob, plan(at("3:0:2", NOW, HOUR, lane="lab")), "hero_unavailable")


def test_a_start_needs_the_player() -> None:
    prob = problem(tasks=(task("1:0:2"),), cal=calendar(absence=((NOW, NOW + HOUR),)))
    assert_violates(prob, plan(at("1:0:2", NOW, 600)), "start_outside_availability")


def test_strict_policy_refuses_an_end_in_sleep() -> None:
    prob = problem(
        tasks=(task("1:0:2", duration_s=2 * HOUR),),
        cal=calendar(sleep=((NOW + HOUR, NOW + 5 * HOUR),)),
        mode="strict",
    )
    assert_violates(prob, plan(at("1:0:2", NOW, 2 * HOUR)), "end_in_sleep")


def test_tolerance_policy_bounds_the_wait_after_an_end() -> None:
    prob = problem(
        tasks=(task("1:0:2", duration_s=2 * HOUR),),
        cal=calendar(sleep=((NOW + HOUR, NOW + 9 * HOUR),)),
        mode="tolerance",
        tolerance_s=600,
    )
    assert_violates(prob, plan(at("1:0:2", NOW, 2 * HOUR)), "idle_beyond_tolerance")


def test_a_task_waits_for_what_it_requires() -> None:
    prob = problem(tasks=(task("1:0:2"), task("2:0:2", requires=("1:0:2",))))
    assert_violates(
        prob,
        plan(at("1:0:2", NOW, 600), at("2:0:2", NOW + 300, 600, lane="builder", slot=0)),
        "precedence",
    )


def test_a_lane_holds_no_more_jobs_than_its_capacity() -> None:
    prob = problem(tasks=(task("1:0:2"), task("2:0:2")))
    assert_violates(prob, plan(at("1:0:2", NOW, 600), at("2:0:2", NOW, 600)), "lane_capacity")


def test_logins_are_bounded_per_day() -> None:
    prob = problem(tasks=(task("1:0:2"), task("2:0:2")), max_logins_per_day=1)
    assert_violates(
        prob, plan(at("1:0:2", NOW, 600), at("2:0:2", NOW + HOUR, 600)), "logins_exceeded"
    )


# --------------------------------------------------------------------------- compiled village

TOWN_HALL = 9810
STORE = 9812
BIG = 9813
SMALL = 9814
OTHER = 9815
STORE_TOP_CAPACITY = 5000


def pack_document() -> dict[str, Any]:
    """An invented pack: one gold storage of two levels, three defenses, a town hall of two."""

    def item(data_id: int, category: str, tags: Sequence[str] = ()) -> dict[str, Any]:
        return {
            "data_id": data_id,
            "name": f"Objet fictif {data_id}",
            "kind": "building",
            "village": "home",
            "lane": "builder",
            "category": category,
            "tags": list(tags),
            "max_count_by_th": {"1": 1},
        }

    def row(data_id: int, level: int, gold: int, *, requires: bool = True) -> dict[str, Any]:
        return {
            "data_id": data_id,
            "level": level,
            "duration_s": 600 * level,
            "cost": {"gold": gold},
            "requires": [{"data_id": TOWN_HALL, "level": 1}] if requires else [],
            "source": "s1",
        }

    return {
        "schema_version": 1,
        "pack_id": "t08-time-only",
        "game_version": "test-0",
        "as_of": "2026-01-01",
        "fictional": True,
        "sources": [{"id": "s1", "label": "Source fictive", "retrieved_at": "2026-01-01"}],
        "items": [
            item(TOWN_HALL, "town_hall", ("town_hall",)),
            item(STORE, "resource_storage", ("storage",)),
            item(BIG, "defense"),
            item(SMALL, "defense"),
            item(OTHER, "defense"),
        ],
        "levels": [
            row(TOWN_HALL, 1, 100, requires=False),
            row(TOWN_HALL, 2, 1000, requires=False),
            row(STORE, 1, 100),
            row(STORE, 2, 1000),
            row(BIG, 1, 10),
            row(BIG, 2, 10 * STORE_TOP_CAPACITY),
            row(SMALL, 1, 10),
            row(SMALL, 2, 4000),
            row(OTHER, 1, 10),
            row(OTHER, 2, 3000),
        ],
        "storage": [
            {"data_id": STORE, "level": 1, "resource": "gold", "capacity": 1000, "source": "s1"},
            {
                "data_id": STORE,
                "level": 2,
                "resource": "gold",
                "capacity": STORE_TOP_CAPACITY,
                "source": "s1",
            },
        ],
    }


VILLAGE_LEVELS = ((TOWN_HALL, 2), (STORE, 2), (BIG, 1), (SMALL, 1), (OTHER, 1))


def compiled_village() -> Any:
    """The village of the invented pack, every storage at its last level, as E07 compiles it."""
    from clashpilot.gamedata.pack import load_pack
    from clashpilot.ingest.state import ManualState, SnapshotItem, VillageSnapshot
    from clashpilot.planning.compile import compile_problem
    from clashpilot.schedule.profile import ScheduleProfile

    snapshot = VillageSnapshot(
        tag="T08TEST",
        exported_at=NOW - 60,
        imported_at=NOW - 60,
        items=tuple(
            SnapshotItem(data_id=d, level=lvl, count=1, section="buildings", village="home")
            for d, lvl in VILLAGE_LEVELS
        ),
    )
    schedule = ScheduleProfile.model_validate(
        {
            "tz": "UTC",
            "weekly": [],
            "exceptions": [],
            "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
        }
    )
    manual = ManualState.model_validate({"builders_total": 2})
    return compile_problem(snapshot, manual, load_pack(pack_document()), schedule, NOW, 7)


def test_no_plan_of_a_compiled_village_gets_a_funds_violation() -> None:
    prob = compiled_village()
    assert {f"{SMALL}:0:2", f"{OTHER}:0:2"} <= {one.id for one in prob.tasks}
    effective_duration = simulator().effective_duration
    everything = plan(
        *(
            at(one.id, prob.now, effective_duration(prob, one, prob.now), lane=one.lane)
            for one in prob.tasks
        )
    )
    result = simulator().simulate(prob, everything)
    found = codes(result)
    assert "lane_capacity" in found, sorted(found)
    assert not found & FUNDS_CODES, f"the plan got {sorted(found & FUNDS_CODES)}"


def test_a_level_beyond_a_storage_at_its_last_level_is_excluded() -> None:
    prob = compiled_village()
    reasons = {(entry.data_id, entry.to_level, entry.reason) for entry in prob.excluded}
    assert (BIG, 2, "exceeds_storage") in reasons, sorted(reasons)
    assert f"{BIG}:0:2" not in {one.id for one in prob.tasks}


def test_the_storage_calculation_lives_in_its_own_module() -> None:
    storage = importlib.import_module("clashpilot.planning.storage")
    source = Path(str(storage.__file__)).read_text(encoding="utf-8")
    assert set(split_words(source)) & set(COST_WORDS), "planning/storage.py never names a cost"
    elsewhere = {
        name: sorted(set(words) & set(COST_WORDS))
        for name, words in planning_words().items()
        if name != "storage.py" and set(words) & set(COST_WORDS)
    }
    assert elsewhere == {}


# --------------------------------------------------------------------------- objective and API

PROFILE = {
    "tz": "UTC",
    "weekly": [],
    "exceptions": [],
    "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
}
VILLAGE = "FICTIF08"
URL = f"/api/villages/{VILLAGE}"


def ok(response: Any, *statuses: int) -> Any:
    assert response.status_code in (statuses or (200,)), response.text
    return response.json()


def client(data_dir: Path) -> TestClient:
    from clashpilot.api.app import create_app
    from clashpilot.settings import Settings

    data_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        data_dir=data_dir,
        frontend_dist=data_dir / "no-dist",
        planner_overrides=dataclasses.asdict(planner_config()),
    )
    return TestClient(create_app(settings, clock=lambda: NOW))


def village_with_a_plan(data_dir: Path) -> TestClient:
    """The invented pack (active), its village exported, two builders, a schedule and a plan."""
    api = client(data_dir)
    pack = pack_document()
    ok(api.post("/api/gamedata/packs", json=pack), 200, 201)
    ok(api.put(f"/api/gamedata/packs/{pack['pack_id']}/active"))
    export = {
        "tag": f"#{VILLAGE}",
        "timestamp": NOW - HOUR,
        "buildings": [{"data": d, "lvl": lvl} for d, lvl in VILLAGE_LEVELS],
    }
    found = ok(
        api.post(
            "/api/villages/import",
            content=json.dumps(export).encode("utf-8"),
            headers={"content-type": "application/json"},
        ),
        200,
        201,
    )
    assert found["village_id"] == VILLAGE, found
    ok(api.put(f"{URL}/manual", json={"builders_total": 2}))
    ok(api.put(f"{URL}/schedule", json=PROFILE))
    ok(api.post(f"{URL}/plans", json={"horizon_days": 7, "engine": "rollout"}), 201)
    return api


def test_the_objective_has_no_spill_weight() -> None:
    from clashpilot.planning.objective import Objective

    assert "spill" not in field_names(Objective)


def test_no_strategy_carries_a_spill_weight(tmp_path: Path) -> None:
    body = ok(client(tmp_path).get("/api/meta/strategies"))
    strategies = body["strategies"]
    assert strategies, body
    carrying = [one["key"] for one in strategies if "spill" in one["weights"]]
    assert carrying == []


def test_a_priority_change_with_a_spill_weight_is_refused(tmp_path: Path) -> None:
    api = village_with_a_plan(tmp_path)
    plan_id = ok(api.get(f"{URL}/plans/latest"))["plan_id"]
    response = api.post(
        f"{URL}/plans/{plan_id}/events",
        json={"type": "priority_changed", "objective": {"spill": 0.5}, "dry_run": True},
    )
    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == "invalid_event"


# --------------------------------------------------------------------------- engines


def digest(chosen: Any) -> str:
    rows = sorted([a.task_id, a.lane, a.lane_slot, a.start, a.end] for a in chosen.assignments)
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


@pytest.mark.parametrize("seed", [1, 2])
def test_rollout_progress_plans_keep_the_digests_of_their_guard(seed: int) -> None:
    guards = load(GUARDS, "t08_acceptance_rollout_guards")
    prob = seeded(60, seed=seed, days=90, mode="progress")
    chosen = PLANNERS["rollout"].solve(prob, default_objective(), planner_config())
    assert digest(chosen) == guards.PROGRESS_DIGESTS[(seed, "rollout")]


def test_the_idle_probe_keeps_its_threshold() -> None:
    probe = load(IDLE_PROBE, "t08_acceptance_idle_probe")
    assert probe.TOLERATED_S <= 900


@pytest.mark.parametrize("engine", ["cpsat", "auto"])
@pytest.mark.parametrize("seed", [1, 2])
def test_solver_progress_plans_are_valid_and_auto_matches_rollout(seed: int, engine: str) -> None:
    if engine not in PLANNERS:
        pytest.skip(f"{engine} is not registered")
    prob = seeded(60, seed=seed, days=90, mode="progress")
    chosen = PLANNERS[engine].solve(prob, default_objective(), planner_config())
    result = judged(prob, chosen)
    assert result.valid, sorted(codes(result))
    if engine == "auto":
        rollout = PLANNERS["rollout"].solve(prob, default_objective(), planner_config())
        assert simulated_score(prob, chosen) >= simulated_score(prob, rollout)


@pytest.mark.parametrize("engine", ENGINES)
def test_every_engine_plans_twenty_strict_tasks_with_sleep(engine: str) -> None:
    prob = seeded(20, seed=1, days=14, mode="strict")
    assert prob.calendar.sleep, "the instance has no sleep window"
    chosen = PLANNERS[engine].solve(prob, default_objective(), planner_config())
    result = judged(prob, chosen)
    assert result.valid, sorted(codes(result))
    assert not set(chosen.warnings) & ENGINE_WARNINGS, chosen.warnings


# --------------------------------------------------------------------------- sweep (SPEC 6)


def _case_parts(chunk: str) -> list[str]:
    parts: list[str] = []
    start = 0
    for index in range(1, len(chunk)):
        previous, char = chunk[index - 1], chunk[index]
        following = chunk[index + 1] if index + 1 < len(chunk) else ""
        lower_to_upper = previous.islower() and char.isupper()
        acronym_end = previous.isupper() and char.isupper() and following.islower()
        if lower_to_upper or acronym_end:
            parts.append(chunk[start:index])
            start = index
    parts.append(chunk[start:])
    return [part.lower() for part in parts if part]


def split_words(text: str) -> list[str]:
    words: list[str] = []
    for chunk in re.split(r"[\W_]+", text):
        if chunk:
            words.extend(_case_parts(chunk))
    return words


def has_sequence(words: Sequence[str], sequence: Sequence[str]) -> bool:
    size = len(sequence)
    return any(
        tuple(words[index : index + size]) == tuple(sequence)
        for index in range(len(words) - size + 1)
    )


def planning_words() -> dict[str, list[str]]:
    """The words of each file of `clashpilot/planning`, by path relative to it."""
    return {
        path.relative_to(PLANNING).as_posix(): split_words(path.read_text(encoding="utf-8"))
        for path in sorted(PLANNING.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


def test_the_sweep_splits_words_as_spec_6_says() -> None:
    assert split_words("stockTimeline") == ["stock", "timeline"]
    assert split_words("HTTPServer.on_demand") == ["http", "server", "on", "demand"]
    assert split_words("stockage storage") == ["stockage", "storage"]
    words = planning_words()
    assert "simulate" in words["simulate.py"]
    assert has_sequence(words["simulate.py"], ("effective", "duration"))


def test_the_planning_package_names_no_economy() -> None:
    offenders: dict[str, list[str]] = {}
    for name, words in planning_words().items():
        found = sorted(set(words) & set(FORBIDDEN_WORDS))
        found += ["_".join(seq) for seq in FORBIDDEN_SEQUENCES if has_sequence(words, seq)]
        if found:
            offenders[name] = found
    assert offenders == {}
