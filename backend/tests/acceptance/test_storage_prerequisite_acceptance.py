"""Acceptance tests for T12: the structural storage prerequisite (SPEC 4.2, ADR-T2). Frozen with
the task.

Guarantees:

- Base case: gold capacity 3000 (one storage at level 1), level 2 of that storage at 9000, an
  upgrade X costing 5000 gold. X is a task of the problem, its `requires` hold the task of the
  storage level 2, and X is not in `excluded`.
- On that case, for each registered engine, the plan starts X at the earliest at the end of the
  storage upgrade; a plan starting X before is refused by `simulate` (violation `precedence`).
- Capacity summed over several storages: with two storages and a price only both upgrades
  together reach, both tasks are required; when one is enough, only the one of largest capacity
  gain is required; at equal gain the shortest, then the smallest task id. Two compilations give
  the same set.
- Unreachable: if every storage upgrade of the pack is not enough, the level is left out with the
  reason `exceeds_storage`, its dependents are left out in cascade, and the plan is computed
  without them.
- Storage under construction in the export: it counts at its finished level; the blocked task
  requires the running job and does not start before its end.
- Transitivity: a storage upgrade itself too expensive for another resource gets its own
  prerequisite; two storages blocking each other are both left out (`exceeds_storage`), without
  an endless loop.
- No effect without excess: an upgrade whose price fits the capacity gets no extra prerequisite;
  a resource without a storage row in the pack blocks nothing.
- Builder base: the same rule applies with `builder_gold` and `builder_elixir` and the storages
  of that village, without reading those of the home village.
- The price read is the pack's with its corrections: after a `PATCH .../levels/{level}` that
  brings the price under the capacity, a new plan no longer carries the prerequisite.
- The explanation of the blocked task, in the plan and in `recommendations/now`, holds a sentence
  naming the storage and its level: « Demande d'abord <nom> niveau <n> : son coût dépasse la
  capacité de stockage actuelle. »; the task sheet lists that storage among its prerequisites.
- The critical path counts that prerequisite: the chain towards the town hall that goes through X
  includes the storage upgrade.

Readings fixed here:

- The base case is the pair of fixtures `fixtures/packs/fictional_pack_storage.json` and
  `fixtures/exports/fictional_export_storage.json` (fictional): the storage « Grenier fictif »
  (9120005) at level 1 holds 3000 gold, its level 2 holds 9000; X is « Canon fictif » (9120004)
  from level 2 to level 3 at 5000 gold. The same village holds the other cases of the fixture:
  « Mortier fictif » level 2 at 2500 gold (fits), « Tour noire fictive » level 2 at 50 000 dark
  elixir (no storage row for that resource), « Arc fictif » level 2 at 20 000 gold (beyond the
  9000 of every storage upgrade of the pack), whose level 3 and « Piege fictif » level 2 (pack
  requirement: Arc level 2) depend on it.
- "a task of the problem", `requires`, `excluded`: the `Problem` that `compile_problem` gives for
  those inputs (called as the frozen E07 test calls it, horizon 90 days), task ids
  `data_id:instance:to_level`. "the task of the storage level 2" = `9120005:0:2`.
- "for each registered engine": one test per name of `PLANNERS`, through the API in process with
  the solver budget of SPEC 7 (`planner_overrides`) and the profile `repro`. "starts X at the
  earliest at the end": the planned assignment of X starts at or after the end of the assignment
  (planned or frozen) of the storage task in the same plan. No plan is pinned beyond that order.
- "a plan starting X before is refused": on the compiled problem, a plan holding the storage
  upgrade at `now` on slot 0 and X at `now` on slot 1 is not valid and carries a `precedence`
  violation on X; the same plan with X at the end of the storage upgrade carries none.
- "summed over several storages": invented packs built here, each storage at level 1 owned once,
  its level 2 a task. Sum: storages A (+6000 gold, 2 h) and B (+3000 gold, 1 h) over a capacity
  of 5000; P at 13 000 needs both; Q at 7000 is reached by either, A has the larger gain. Ties: C
  and D (+3000 gold each, 2 h and 1 h) over 4000 gold, R at 6000 requires D only; F and G (+3000
  elixir each, 1 h each) over 4000 elixir, S at 6000 requires F only (`9150007:0:2` sorts before
  `9150008:0:2`). "required" = in the `requires` of the blocked task; "only" = the other one is
  not there. "Two compilations": compiling the same inputs twice gives the same `requires`.
- "the plan is computed without them": `POST plans` answers 201 and none of the three left-out
  levels is an assignment; the left-out levels are listed in the plan's `excluded`. Each
  unreachable case also checks that X of the same village is a task (the rule exists).
- "under construction": the fixture export with a timer on the storage (level 1 towards 2,
  ending 30 minutes after `now`): the problem holds a frozen job `9120005:0:2`, X requires it and
  is not left out, and the plan of each engine starts X at or after that job's end.
- "Transitivity" and the cycle: invented packs. Chain: the gold storage level 2 costs 5000 elixir
  over an elixir capacity of 3000; the elixir storage level 2 fits. Cycle: each storage level 2
  costs 5000 of the other resource over a capacity of 3000. "without an endless loop": the
  compilation returns within the pytest timeout.
- "no extra prerequisite": the `requires` of the fitting task are exactly those the pack and its
  previous level give (none here, the town hall level being finished).
- "Builder base": an invented pack holding both villages; `compile_problem(..., base="builder")`
  with `builder_base_builders` typed. The home storage carries a `builder_gold` capacity row large
  enough to hold every builder upgrade: reading it would remove the prerequisite.
- "the explanation ... in the plan": the explanations stored with the latest plan
  (`storage.plans.latest_plan`); "in `recommendations/now`": the start action of X read at the
  clock set to X's planned start. "holds a sentence": one `message` of `why.reasons`,
  `advantages` or `drawbacks` contains it, apostrophes and spaces normalised (typographic
  apostrophe and non-breaking spaces read as plain ones).
- "the task sheet lists that storage": the sheet (`pages/TaskSheet.tsx`) shows the `requires` of
  the assignment of the plan; that list holds `9120005:0:2` in `GET plans/latest`.
- "the chain ... through X": in `GET .../critical-path`, a chain whose `task_ids` hold X also
  holds `9120005:0:2`, before X.
- The words of the sweep rule of SPEC 6 do not appear in this file.
"""

from __future__ import annotations

import copy
import dataclasses
import datetime
import json
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import clashpilot.planning  # noqa: F401  (registers the engines)
from clashpilot.api.app import create_app
from clashpilot.planning.registry import PLANNERS
from clashpilot.settings import Settings

HOUR = 3600
NOW = int(datetime.datetime(2026, 6, 10, 8, 0, tzinfo=datetime.UTC).timestamp())

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
PACK_FILE = FIXTURES / "packs" / "fictional_pack_storage.json"
EXPORT_FILE = FIXTURES / "exports" / "fictional_export_storage.json"
VILLAGE = "FICTIFGRENIER"

STORE = 9120005
STORE_NAME = "Grenier fictif"
STORE_TASK = f"{STORE}:0:2"
X = 9120004
X_TASK = f"{X}:0:3"
FITTING_TASK = "9120006:0:2"
DARK_TASK = "9120007:0:2"
UNREACHABLE = 9120008
UNREACHABLE_TASK = f"{UNREACHABLE}:0:2"
LEFT_OUT = (UNREACHABLE_TASK, f"{UNREACHABLE}:0:3", "9120009:0:2")

SENTENCE = (
    f"Demande d'abord {STORE_NAME} niveau 2 : son coût dépasse la capacité de stockage actuelle."
)

OVERRIDES = {"max_rollouts": 200, "solver_window_days": 3, "solver_max_deterministic_time": 3.0}
PROFILE = {
    "tz": "UTC",
    "weekly": [],
    "exceptions": [],
    "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
}
ENGINES = sorted(PLANNERS)
RUNNING_LEFT_S = 30 * 60  # the storage job of the "under construction" export ends then


# --------------------------------------------------------------------------- fixture documents


def pack_fixture() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(PACK_FILE.read_text(encoding="utf-8"))
    return document


def export_fixture(*, storage_running: bool = False) -> dict[str, Any]:
    """The fixture export, exported an hour before `NOW`; with `storage_running`, the storage is
    at level 1 with a timer towards level 2 ending `RUNNING_LEFT_S` after `NOW`."""
    document: dict[str, Any] = json.loads(EXPORT_FILE.read_text(encoding="utf-8"))
    document["timestamp"] = NOW - HOUR
    if storage_running:
        for entry in document["buildings"]:
            if entry["data"] == STORE:
                assert entry["lvl"] == 1, entry
                entry["timer"] = HOUR + RUNNING_LEFT_S
    return document


# --------------------------------------------------------------------------- compilation


def schedule() -> Any:
    from clashpilot.schedule.profile import ScheduleProfile

    return ScheduleProfile.model_validate(PROFILE)


def compile_fixture(*, storage_running: bool = False) -> Any:
    """The `Problem` of the fixture village at `NOW`, as the frozen E07 test compiles one."""
    from clashpilot.gamedata.pack import load_pack
    from clashpilot.ingest.export import parse_export
    from clashpilot.ingest.state import ManualState
    from clashpilot.planning.compile import compile_problem

    snapshot = parse_export(export_fixture(storage_running=storage_running), NOW - HOUR)
    manual = ManualState.model_validate({})
    return compile_problem(snapshot, manual, load_pack(pack_fixture()), schedule(), NOW, 90)


def compile_village(
    document: Mapping[str, Any],
    owned: Iterable[tuple[int, int, str]],
    *,
    base: str = "home",
) -> Any:
    """The `Problem` of an invented village: `owned` = (data_id, level, village), one instance
    each; two builders at home, one on the builder base."""
    from clashpilot.gamedata.pack import load_pack
    from clashpilot.ingest.state import ManualState, SnapshotItem, VillageSnapshot
    from clashpilot.planning.compile import compile_problem

    items = tuple(
        SnapshotItem(
            data_id=data_id,
            level=level,
            count=1,
            section="buildings" if village == "home" else "buildings2",
            village=village,
        )
        for data_id, level, village in owned
    )
    snapshot = VillageSnapshot(
        tag="T12TEST", exported_at=NOW - 60, imported_at=NOW - 60, items=items
    )
    manual = ManualState.model_validate({"builders_total": 2, "builder_base_builders": 1})
    return compile_problem(
        snapshot, manual, load_pack(dict(document)), schedule(), NOW, 90, base=base
    )


def task_ids(problem: Any) -> set[str]:
    return {task.id for task in problem.tasks}


def requires_of(problem: Any, name: str) -> set[str]:
    found = {task.id: task for task in problem.tasks}
    assert name in found, (
        f"{name} is not a task of the problem: it is left out as "
        f"{excluded_reasons(problem).get(name)!r}"
    )
    return set(found[name].requires)


def excluded_reasons(problem: Any) -> dict[str, str]:
    return {
        f"{entry.data_id}:{entry.instance}:{entry.to_level}": entry.reason
        for entry in problem.excluded
    }


# --------------------------------------------------------------------------- invented packs


def invented_pack(
    pack_id: str,
    items: Sequence[dict[str, Any]],
    levels: Sequence[dict[str, Any]],
    storage: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "pack_id": pack_id,
        "game_version": "test-0",
        "as_of": "2026-01-01",
        "fictional": True,
        "sources": [{"id": "s1", "label": "Source fictive", "retrieved_at": "2026-01-01"}],
        "items": list(items),
        "levels": list(levels),
        "storage": list(storage),
    }


def item(
    data_id: int, *, category: str = "defense", tags: Sequence[str] = (), village: str = "home"
) -> dict[str, Any]:
    return {
        "data_id": data_id,
        "name": f"Objet fictif {data_id}",
        "kind": "building",
        "village": village,
        "lane": "builder",
        "category": category,
        "tags": list(tags),
        "max_count_by_th": {"1": 1},
    }


def row(data_id: int, level: int, duration_s: int, price: Mapping[str, int]) -> dict[str, Any]:
    return {
        "data_id": data_id,
        "level": level,
        "duration_s": duration_s,
        "cost": dict(price),
        "requires": [],
        "source": "s1",
    }


def holds(data_id: int, level: int, resource: str, capacity: int) -> dict[str, Any]:
    return {
        "data_id": data_id,
        "level": level,
        "resource": resource,
        "capacity": capacity,
        "source": "s1",
    }


def town_hall(data_id: int, village: str = "home") -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A town hall of three levels, owned at level 2 (the target is level 3)."""
    return (
        item(data_id, category="town_hall", tags=("town_hall",), village=village),
        [row(data_id, level, 600 * level, {}) for level in (1, 2, 3)],
    )


def storage_item(
    data_id: int,
    resource: str,
    capacities: tuple[int, int],
    *,
    duration_s: int,
    price: Mapping[str, int],
    village: str = "home",
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """A storage of two levels holding `capacities` of `resource`; its level 2 takes `duration_s`
    and costs `price`."""
    return (
        item(data_id, category="resource_storage", tags=("storage",), village=village),
        [row(data_id, 1, 60, {}), row(data_id, 2, duration_s, price)],
        [
            holds(data_id, 1, resource, capacities[0]),
            holds(data_id, 2, resource, capacities[1]),
        ],
    )


def upgrade(
    data_id: int, price: Mapping[str, int], village: str = "home"
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A building of two levels whose level 2 costs `price`."""
    return (
        item(data_id, village=village),
        [row(data_id, 1, 30, {}), row(data_id, 2, 1800, price)],
    )


def assemble(
    pack_id: str,
    town_halls: Sequence[tuple[dict[str, Any], list[dict[str, Any]]]],
    storages: Sequence[tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]],
    upgrades: Sequence[tuple[dict[str, Any], list[dict[str, Any]]]],
) -> dict[str, Any]:
    items = [one[0] for one in (*town_halls, *storages, *upgrades)]
    levels = [line for one in (*town_halls, *storages, *upgrades) for line in one[1]]
    storage = [line for one in storages for line in one[2]]
    return invented_pack(pack_id, items, levels, storage)


def owned_at_start(document: Mapping[str, Any]) -> list[tuple[int, int, str]]:
    """Every item owned once: a town hall at level 2, everything else at level 1."""
    return [
        (one["data_id"], 2 if "town_hall" in one["tags"] else 1, one["village"])
        for one in document["items"]
    ]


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
    path: str = f"/api/villages/{VILLAGE}"


def ok(response: Any, *codes: int) -> Any:
    assert response.status_code in (codes or (200,)), response.text
    return response.json()


def village(tmp_path: Path, *, storage_running: bool = False) -> Village:
    clock = Clock(NOW)
    settings = Settings(
        data_dir=tmp_path, frontend_dist=tmp_path / "no-dist", planner_overrides=dict(OVERRIDES)
    )
    v = Village(TestClient(create_app(settings, clock=clock)), clock, tmp_path)
    pack = pack_fixture()
    ok(v.client.post("/api/gamedata/packs", json=pack), 200, 201)
    ok(v.client.put(f"/api/gamedata/packs/{pack['pack_id']}/active"))
    ok(
        v.client.post(
            "/api/villages/import",
            content=json.dumps(export_fixture(storage_running=storage_running)).encode("utf-8"),
            headers={"content-type": "application/json"},
        ),
        200,
        201,
    )
    ok(v.client.put(f"{v.path}/schedule", json=PROFILE))
    return v


def post_plan(v: Village, engine: str = "rollout") -> dict[str, Any]:
    plan: dict[str, Any] = ok(
        v.client.post(f"{v.path}/plans", json={"engine": engine, "profile": "repro"}), 201
    )
    return plan


def row_of(plan: Mapping[str, Any], name: str) -> dict[str, Any]:
    rows = [a for a in plan["assignments"] if a["task_id"] == name]
    assert rows, (
        f"{name} is not in the plan; left out: "
        f"{[(e['data_id'], e['to_level'], e['reason']) for e in plan['excluded']]}"
    )
    found: dict[str, Any] = rows[0]
    return found


def plain(text: str) -> str:
    """Typographic apostrophes and non-breaking spaces read as plain ones, spaces collapsed."""
    for apostrophe in (chr(0x2019), chr(0x2018)):
        text = text.replace(apostrophe, "'")
    for space in (chr(0x00A0), chr(0x202F)):
        text = text.replace(space, " ")
    return " ".join(text.split())


def messages(explanation: Mapping[str, Any]) -> list[str]:
    entries: Iterator[Any] = iter(
        [
            *explanation.get("why", {}).get("reasons", []),
            *explanation.get("advantages", []),
            *explanation.get("drawbacks", []),
        ]
    )
    return [plain(str(entry.get("message", ""))) for entry in entries]


def has_sentence(explanation: Mapping[str, Any]) -> bool:
    return any(plain(SENTENCE) in message for message in messages(explanation))


# --------------------------------------------------------------------------- helper witnesses


def test_the_helpers_find_what_already_exists() -> None:
    """Positive witnesses: each reader answers true on what the repository already gives."""
    problem = compile_fixture()
    assert STORE_TASK in task_ids(problem)
    assert requires_of(problem, STORE_TASK) == set()
    assert excluded_reasons(problem).get(UNREACHABLE_TASK) == "exceeds_storage"
    running = compile_fixture(storage_running=True)
    assert STORE_TASK in {job.task_id for job in running.frozen}
    typographic = SENTENCE.replace("'", chr(0x2019)).replace(" : ", chr(0x00A0) + ": ")
    assert has_sentence({"why": {"reasons": [{"message": typographic}]}})
    assert not has_sentence({"why": {"reasons": [{"message": "Autre phrase."}]}})


def test_the_http_readers_find_what_already_exists(tmp_path: Path) -> None:
    from clashpilot.storage.db import open_db
    from clashpilot.storage.plans import latest_plan

    v = village(tmp_path)
    plan = post_plan(v)
    storage = row_of(plan, STORE_TASK)
    assert storage["status"] == "planned"
    with open_db(tmp_path) as connection:
        stored = latest_plan(connection, VILLAGE)
    assert stored is not None
    assert any("de valeur par heure" in m for m in messages(stored.explanations[STORE_TASK]))
    v.clock.now = storage["start"]
    answer = ok(v.client.get(f"{v.path}/recommendations/now"))
    action = next(a for a in answer["actions"] if a["task_id"] == STORE_TASK)
    assert any("de valeur par heure" in m for m in messages(action))
    path = ok(v.client.get(f"{v.path}/critical-path"))
    assert any(STORE_TASK in c["task_ids"] for c in path["chains"]), path["chains"]


# --------------------------------------------------------------------------- base case


def test_the_level_beyond_the_capacity_is_a_task_requiring_the_storage() -> None:
    problem = compile_fixture()
    assert X_TASK not in excluded_reasons(problem), excluded_reasons(problem)
    assert STORE_TASK in task_ids(problem)
    assert STORE_TASK in requires_of(problem, X_TASK)


@pytest.mark.parametrize("engine", ENGINES)
def test_each_engine_starts_the_level_after_the_storage_upgrade(
    tmp_path: Path, engine: str
) -> None:
    v = village(tmp_path)
    plan = post_plan(v, engine)
    blocked, storage = row_of(plan, X_TASK), row_of(plan, STORE_TASK)
    assert blocked["status"] == "planned"
    assert blocked["start"] >= storage["end"], (blocked, storage)


def test_a_plan_starting_the_level_before_the_storage_end_is_refused() -> None:
    from clashpilot.planning.model import Assignment, Plan, Proof
    from clashpilot.planning.simulate import simulate

    problem = compile_fixture()
    requires_of(problem, X_TASK)  # names a missing task before any simulation
    durations = {task.id: task.duration_s for task in problem.tasks}

    def judged(x_start: int) -> Any:
        assignments = (
            Assignment(STORE_TASK, "builder", 0, NOW, NOW + durations[STORE_TASK]),
            Assignment(X_TASK, "builder", 1, x_start, x_start + durations[X_TASK]),
        )
        return simulate(problem, Plan(assignments, "test", Proof(kind="heuristic", objective=0.0)))

    early = judged(NOW)
    assert not early.valid
    assert any(
        v.code == "precedence" and v.task_id == X_TASK and v.detail == STORE_TASK
        for v in early.violations
    ), early.violations
    after = judged(NOW + durations[STORE_TASK])
    assert not any(v.code == "precedence" for v in after.violations), after.violations


# --------------------------------------------------------------------------- several storages

SUM_A, SUM_B, SUM_P, SUM_Q = 9140005, 9140006, 9140007, 9140008
TIE_C, TIE_D, TIE_F, TIE_G, TIE_R, TIE_S = 9150005, 9150006, 9150007, 9150008, 9150009, 9150010


def summed_pack() -> dict[str, Any]:
    return assemble(
        "t12-summed",
        [town_hall(9140001)],
        [
            storage_item(SUM_A, "gold", (3000, 9000), duration_s=2 * HOUR, price={"gold": 500}),
            storage_item(SUM_B, "gold", (2000, 5000), duration_s=HOUR, price={"gold": 500}),
        ],
        [upgrade(SUM_P, {"gold": 13000}), upgrade(SUM_Q, {"gold": 7000})],
    )


def tied_pack() -> dict[str, Any]:
    return assemble(
        "t12-tied",
        [town_hall(9150001)],
        [
            storage_item(TIE_C, "gold", (2000, 5000), duration_s=2 * HOUR, price={"gold": 500}),
            storage_item(TIE_D, "gold", (2000, 5000), duration_s=HOUR, price={"gold": 500}),
            storage_item(TIE_F, "elixir", (2000, 5000), duration_s=HOUR, price={"elixir": 500}),
            storage_item(TIE_G, "elixir", (2000, 5000), duration_s=HOUR, price={"elixir": 500}),
        ],
        [upgrade(TIE_R, {"gold": 6000}), upgrade(TIE_S, {"elixir": 6000})],
    )


def test_a_price_only_two_storages_reach_requires_both() -> None:
    document = summed_pack()
    problem = compile_village(document, owned_at_start(document))
    assert {f"{SUM_A}:0:2", f"{SUM_B}:0:2"} <= requires_of(problem, f"{SUM_P}:0:2")


def test_one_storage_enough_requires_only_the_largest_gain() -> None:
    document = summed_pack()
    problem = compile_village(document, owned_at_start(document))
    required = requires_of(problem, f"{SUM_Q}:0:2")
    assert f"{SUM_A}:0:2" in required
    assert f"{SUM_B}:0:2" not in required


def test_at_equal_gain_the_shortest_then_the_smallest_task_id() -> None:
    document = tied_pack()
    problem = compile_village(document, owned_at_start(document))
    by_duration = requires_of(problem, f"{TIE_R}:0:2")
    assert f"{TIE_D}:0:2" in by_duration
    assert f"{TIE_C}:0:2" not in by_duration
    by_id = requires_of(problem, f"{TIE_S}:0:2")
    assert f"{TIE_F}:0:2" in by_id
    assert f"{TIE_G}:0:2" not in by_id


def test_two_compilations_give_the_same_set() -> None:
    for document in (summed_pack(), tied_pack()):
        first = compile_village(copy.deepcopy(document), owned_at_start(document))
        second = compile_village(copy.deepcopy(document), owned_at_start(document))
        assert {t.id: set(t.requires) for t in first.tasks} == {
            t.id: set(t.requires) for t in second.tasks
        }
        assert excluded_reasons(first) == excluded_reasons(second)
    problem = compile_village(summed_pack(), owned_at_start(summed_pack()))
    assert f"{SUM_A}:0:2" in requires_of(problem, f"{SUM_P}:0:2")


# --------------------------------------------------------------------------- unreachable


def test_a_level_no_storage_upgrade_reaches_is_left_out_with_its_dependents() -> None:
    problem = compile_fixture()
    reasons = excluded_reasons(problem)
    assert reasons.get(UNREACHABLE_TASK) == "exceeds_storage", reasons
    for name in LEFT_OUT:
        assert name in reasons, reasons
        assert name not in task_ids(problem)
    assert STORE_TASK in requires_of(problem, X_TASK)


def test_the_plan_is_computed_without_the_unreachable_levels(tmp_path: Path) -> None:
    plan = post_plan(village(tmp_path))
    planned = {a["task_id"] for a in plan["assignments"]}
    assert not planned & set(LEFT_OUT), sorted(planned & set(LEFT_OUT))
    left_out = {f"{e['data_id']}:{e['instance']}:{e['to_level']}": e for e in plan["excluded"]}
    assert set(LEFT_OUT) <= set(left_out), sorted(left_out)
    assert left_out[UNREACHABLE_TASK]["reason"] == "exceeds_storage"
    assert X_TASK in planned and STORE_TASK in planned


# --------------------------------------------------------------------------- running storage


def test_a_running_storage_counts_at_its_finished_level_and_is_required() -> None:
    problem = compile_fixture(storage_running=True)
    frozen = {job.task_id: job for job in problem.frozen}
    assert STORE_TASK in frozen, sorted(frozen)
    assert frozen[STORE_TASK].end == NOW + RUNNING_LEFT_S
    assert X_TASK not in excluded_reasons(problem), excluded_reasons(problem)
    assert STORE_TASK in requires_of(problem, X_TASK)


@pytest.mark.parametrize("engine", ENGINES)
def test_the_blocked_level_waits_for_the_running_storage(tmp_path: Path, engine: str) -> None:
    plan = post_plan(village(tmp_path, storage_running=True), engine)
    storage, blocked = row_of(plan, STORE_TASK), row_of(plan, X_TASK)
    assert storage["status"] == "frozen"
    assert storage["end"] == NOW + RUNNING_LEFT_S
    assert blocked["start"] >= storage["end"], (blocked, storage)


# --------------------------------------------------------------------------- transitivity

CHAIN_GOLD, CHAIN_ELIXIR, CHAIN_X = 9160005, 9160006, 9160007
CYCLE_GOLD, CYCLE_ELIXIR, CYCLE_X = 9170005, 9170006, 9170007


def test_a_storage_upgrade_too_expensive_gets_its_own_prerequisite() -> None:
    document = assemble(
        "t12-chain",
        [town_hall(9160001)],
        [
            storage_item(CHAIN_GOLD, "gold", (3000, 9000), duration_s=HOUR, price={"elixir": 5000}),
            storage_item(
                CHAIN_ELIXIR, "elixir", (3000, 9000), duration_s=HOUR, price={"gold": 1000}
            ),
        ],
        [upgrade(CHAIN_X, {"gold": 5000})],
    )
    problem = compile_village(document, owned_at_start(document))
    assert excluded_reasons(problem) == {}, excluded_reasons(problem)
    assert f"{CHAIN_GOLD}:0:2" in requires_of(problem, f"{CHAIN_X}:0:2")
    assert f"{CHAIN_ELIXIR}:0:2" in requires_of(problem, f"{CHAIN_GOLD}:0:2")


def test_two_storages_blocking_each_other_are_both_left_out() -> None:
    document = assemble(
        "t12-cycle",
        [town_hall(9170001)],
        [
            storage_item(CYCLE_GOLD, "gold", (3000, 9000), duration_s=HOUR, price={"elixir": 5000}),
            storage_item(
                CYCLE_ELIXIR, "elixir", (3000, 9000), duration_s=HOUR, price={"gold": 5000}
            ),
        ],
        [upgrade(CYCLE_X, {"gold": 5000})],
    )
    problem = compile_village(document, owned_at_start(document))
    reasons = excluded_reasons(problem)
    assert reasons.get(f"{CYCLE_GOLD}:0:2") == "exceeds_storage", reasons
    assert reasons.get(f"{CYCLE_ELIXIR}:0:2") == "exceeds_storage", reasons
    assert f"{CYCLE_X}:0:2" in reasons, reasons
    names = task_ids(problem)
    assert not names & {f"{CYCLE_GOLD}:0:2", f"{CYCLE_ELIXIR}:0:2", f"{CYCLE_X}:0:2"}
    # the same village with a storage that can grow: the rule exists
    fixture = compile_fixture()
    assert STORE_TASK in requires_of(fixture, X_TASK)


# --------------------------------------------------------------------------- no excess


def test_a_fitting_price_or_a_resource_without_storage_adds_no_prerequisite() -> None:
    problem = compile_fixture()
    assert requires_of(problem, FITTING_TASK) == set()
    assert requires_of(problem, DARK_TASK) == set()
    assert STORE_TASK in requires_of(problem, X_TASK)


# --------------------------------------------------------------------------- builder base

HOME_HALL, HOME_STORE = 9130101, 9130105
BUILDER_HALL, BUILDER_GOLD, BUILDER_ELIXIR = 9130001, 9130005, 9130006
BUILDER_X, BUILDER_Y = 9130004, 9130007


def test_the_builder_base_uses_its_own_storages() -> None:
    home_store = storage_item(
        HOME_STORE, "gold", (3000, 9000), duration_s=HOUR, price={"gold": 500}
    )
    # a home storage holding builder gold too: reading it would hold every builder upgrade
    home_store[2].extend(
        [
            holds(HOME_STORE, 1, "builder_gold", 100_000),
            holds(HOME_STORE, 2, "builder_gold", 200_000),
        ]
    )
    document = assemble(
        "t12-builder",
        [town_hall(HOME_HALL), town_hall(BUILDER_HALL, village="builder")],
        [
            home_store,
            storage_item(
                BUILDER_GOLD,
                "builder_gold",
                (3000, 9000),
                duration_s=HOUR,
                price={"builder_gold": 500},
                village="builder",
            ),
            storage_item(
                BUILDER_ELIXIR,
                "builder_elixir",
                (2000, 6000),
                duration_s=HOUR,
                price={"builder_elixir": 500},
                village="builder",
            ),
        ],
        [
            upgrade(BUILDER_X, {"builder_gold": 5000}, village="builder"),
            upgrade(BUILDER_Y, {"builder_elixir": 4000}, village="builder"),
        ],
    )
    problem = compile_village(document, owned_at_start(document), base="builder")
    reasons = excluded_reasons(problem)
    assert f"{BUILDER_X}:0:2" not in reasons and f"{BUILDER_Y}:0:2" not in reasons, reasons
    assert f"{BUILDER_GOLD}:0:2" in requires_of(problem, f"{BUILDER_X}:0:2")
    assert f"{BUILDER_ELIXIR}:0:2" in requires_of(problem, f"{BUILDER_Y}:0:2")


# --------------------------------------------------------------------------- pack corrections


def test_a_corrected_price_under_the_capacity_drops_the_prerequisite(tmp_path: Path) -> None:
    v = village(tmp_path)
    before = post_plan(v)
    assert STORE_TASK in row_of(before, X_TASK)["requires"]
    pack_id = pack_fixture()["pack_id"]
    ok(
        v.client.patch(
            f"/api/gamedata/packs/{pack_id}/items/{X}/levels/3", json={"cost": {"gold": 2500}}
        )
    )
    after = post_plan(v)
    assert STORE_TASK not in row_of(after, X_TASK)["requires"]


# --------------------------------------------------------------------------- explanation


def test_the_plan_explains_the_storage_prerequisite_and_lists_it(tmp_path: Path) -> None:
    from clashpilot.storage.db import open_db
    from clashpilot.storage.plans import latest_plan

    v = village(tmp_path)
    post_plan(v)
    latest = ok(v.client.get(f"{v.path}/plans/latest"))
    assert STORE_TASK in row_of(latest, X_TASK)["requires"]
    with open_db(tmp_path) as connection:
        stored = latest_plan(connection, VILLAGE)
    assert stored is not None
    explanation = stored.explanations[X_TASK]
    assert has_sentence(explanation), messages(explanation)


def test_recommendations_now_explain_the_storage_prerequisite(tmp_path: Path) -> None:
    v = village(tmp_path)
    plan = post_plan(v)
    v.clock.now = row_of(plan, X_TASK)["start"]
    answer = ok(v.client.get(f"{v.path}/recommendations/now"))
    actions = [a for a in answer["actions"] if a["task_id"] == X_TASK]
    assert actions, [(a["action"], a["task_id"]) for a in answer["actions"]]
    assert has_sentence(actions[0]), messages(actions[0])


# --------------------------------------------------------------------------- critical path


def test_the_critical_chain_through_the_level_includes_the_storage_upgrade(
    tmp_path: Path,
) -> None:
    v = village(tmp_path)
    path = ok(v.client.get(f"{v.path}/critical-path"))
    chains = [c["task_ids"] for c in path["chains"] if X_TASK in c["task_ids"]]
    assert chains, [c["task_ids"] for c in path["chains"]]
    chain = chains[0]
    assert STORE_TASK in chain, chain
    assert chain.index(STORE_TASK) < chain.index(X_TASK), chain
