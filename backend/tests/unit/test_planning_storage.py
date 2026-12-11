"""Unit tests of the storage prerequisite (SPEC 4.2, ADR-T2): `planning/storage.py`, its use by
the compiler, the explanation and the input hash."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from typing import Any

from clashpilot.gamedata.pack import GamePack, load_pack
from clashpilot.ingest.state import ManualState, SnapshotItem, VillageSnapshot
from clashpilot.planning.compile import compile_problem
from clashpilot.planning.explain import explain_plan
from clashpilot.planning.model import Assignment, Plan, Problem, Proof
from clashpilot.planning.service import DEFAULT_OBJECTIVE, input_hash
from clashpilot.planning.simulate import simulate
from clashpilot.planning.storage import capacities, storage_prerequisites
from clashpilot.planning.strategies import town_hall_last
from clashpilot.schedule.profile import ScheduleProfile

NOW = 1_781_078_400
HOUR = 3600
TOWN_HALL = 9180001
STORE = 9180005
OTHER_STORE = 9180006
BIG = 9180007
LOOP_A = 9180008
LOOP_B = 9180009


def row(
    data_id: int,
    level: int,
    price: Mapping[str, int],
    *,
    duration_s: int = 600,
    requires: Sequence[tuple[int, int]] = (),
) -> dict[str, Any]:
    return {
        "data_id": data_id,
        "level": level,
        "duration_s": duration_s,
        "cost": dict(price),
        "requires": [{"data_id": d, "level": lvl} for d, lvl in requires],
        "source": "s1",
    }


def item(data_id: int, tags: Sequence[str] = ()) -> dict[str, Any]:
    return {
        "data_id": data_id,
        "name": f"Objet {data_id}",
        "kind": "building",
        "village": "home",
        "lane": "builder",
        "category": "defense",
        "tags": list(tags),
        "max_count_by_th": {"1": 1},
    }


def holds(data_id: int, level: int, capacity: int, resource: str = "gold") -> dict[str, Any]:
    return {
        "data_id": data_id,
        "level": level,
        "resource": resource,
        "capacity": capacity,
        "source": "s1",
    }


def make_pack(
    items: Sequence[dict[str, Any]],
    levels: Sequence[dict[str, Any]],
    storage: Sequence[dict[str, Any]],
) -> GamePack:
    return load_pack(
        {
            "schema_version": 1,
            "pack_id": "unit-storage",
            "game_version": "test-0",
            "as_of": "2026-01-01",
            "fictional": True,
            "sources": [{"id": "s1", "label": "Source fictive", "retrieved_at": "2026-01-01"}],
            "items": list(items),
            "levels": list(levels),
            "storage": list(storage),
        }
    )


def store_pack(*, big_price: int) -> GamePack:
    """A storage of four levels (1000, 2000, 6000, 7000 gold) and BIG, whose level 2 costs
    `big_price` gold; a second storage OTHER_STORE (1000, then 3000 gold)."""
    return make_pack(
        [item(STORE, ("storage",)), item(OTHER_STORE, ("storage",)), item(BIG)],
        [
            *(row(STORE, level, {}) for level in (1, 2, 3, 4)),
            row(OTHER_STORE, 1, {}),
            row(OTHER_STORE, 2, {}),
            row(BIG, 1, {}),
            row(BIG, 2, {"gold": big_price}),
        ],
        [
            holds(STORE, 1, 1000),
            holds(STORE, 2, 2000),
            holds(STORE, 3, 6000),
            holds(STORE, 4, 7000),
            holds(OTHER_STORE, 1, 1000),
            holds(OTHER_STORE, 2, 3000),
        ],
    )


def compiled(pack: GamePack, owned: Sequence[tuple[int, int]]) -> Problem:
    snapshot = VillageSnapshot(
        tag="UNIT",
        exported_at=NOW - 60,
        imported_at=NOW - 60,
        items=tuple(
            SnapshotItem(data_id=d, level=lvl, count=1, section="buildings", village="home")
            for d, lvl in owned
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
    return compile_problem(snapshot, manual, pack, schedule, NOW, 30)


def test_capacities_sum_the_rows_of_the_finished_levels() -> None:
    pack = store_pack(big_price=1)
    assert capacities(pack, {(STORE, 0): 2, (OTHER_STORE, 0): 1}) == {"gold": 3000}
    assert capacities(pack, {(BIG, 0): 1}) == {}


def test_a_fitting_price_is_not_answered() -> None:
    pack = store_pack(big_price=2000)
    storages = {(STORE, 0): 1, (OTHER_STORE, 0): 1}
    upgrades = {f"{STORE}:0:2": 600, f"{OTHER_STORE}:0:2": 600}
    assert storage_prerequisites(pack, storages, upgrades, [f"{BIG}:0:2"]) == {}


def test_only_the_highest_chosen_level_of_a_storage_is_required() -> None:
    # 2000 held; STORE level 3 (+4000) only comes after level 2 (+1000), OTHER_STORE gives +2000
    pack = store_pack(big_price=7000)
    storages = {(STORE, 0): 1, (OTHER_STORE, 0): 1}
    upgrades = {f"{STORE}:0:2": 600, f"{STORE}:0:3": 600, f"{OTHER_STORE}:0:2": 600}
    answer = storage_prerequisites(pack, storages, upgrades, [f"{BIG}:0:2"])
    assert answer == {f"{BIG}:0:2": (f"{STORE}:0:3", f"{OTHER_STORE}:0:2")}


def test_a_level_beyond_every_upgrade_gets_none() -> None:
    pack = store_pack(big_price=100_000)
    storages = {(STORE, 0): 1, (OTHER_STORE, 0): 1}
    upgrades = {f"{STORE}:0:{lvl}": 600 for lvl in (2, 3, 4)} | {f"{OTHER_STORE}:0:2": 600}
    assert storage_prerequisites(pack, storages, upgrades, [f"{BIG}:0:2"]) == {f"{BIG}:0:2": None}


def test_an_upgrade_that_cannot_happen_is_not_chosen() -> None:
    # 2000 held; OTHER_STORE level 2 (+2000) would reach 3500, but it is no task nor running job
    pack = store_pack(big_price=3500)
    storages = {(STORE, 0): 1, (OTHER_STORE, 0): 1}
    answer = storage_prerequisites(pack, storages, {f"{STORE}:0:2": 600}, [f"{BIG}:0:2"])
    assert answer == {f"{BIG}:0:2": None}
    upgrades = {f"{STORE}:0:2": 600, f"{OTHER_STORE}:0:2": 600}
    answer = storage_prerequisites(pack, storages, upgrades, [f"{BIG}:0:2"])
    assert answer == {f"{BIG}:0:2": (f"{OTHER_STORE}:0:2",)}


def test_the_running_job_time_left_breaks_a_tie_of_gain() -> None:
    pack = make_pack(
        [item(STORE, ("storage",)), item(OTHER_STORE, ("storage",)), item(BIG)],
        [
            row(STORE, 1, {}),
            row(STORE, 2, {}),
            row(OTHER_STORE, 1, {}),
            row(OTHER_STORE, 2, {}),
            row(BIG, 1, {}),
            row(BIG, 2, {"gold": 3000}),
        ],
        [holds(d, lvl, cap) for d in (STORE, OTHER_STORE) for lvl, cap in ((1, 1000), (2, 3000))],
    )
    storages = {(STORE, 0): 1, (OTHER_STORE, 0): 1}
    upgrades = {f"{STORE}:0:2": 7200, f"{OTHER_STORE}:0:2": 300}
    answer = storage_prerequisites(pack, storages, upgrades, [f"{BIG}:0:2"])
    assert answer == {f"{BIG}:0:2": (f"{OTHER_STORE}:0:2",)}


def test_a_storage_level_never_waits_for_itself() -> None:
    # STORE level 2 costs more than the 1000 held: only its own upgrade could help
    pack = make_pack(
        [item(STORE, ("storage",))],
        [row(STORE, 1, {}), row(STORE, 2, {"gold": 1500})],
        [holds(STORE, 1, 1000), holds(STORE, 2, 3000)],
    )
    answer = storage_prerequisites(pack, {(STORE, 0): 1}, {f"{STORE}:0:2": 600}, [f"{STORE}:0:2"])
    assert answer == {f"{STORE}:0:2": None}


def test_a_town_hall_holding_capacity_is_a_storage() -> None:
    pack = make_pack(
        [item(TOWN_HALL, ("town_hall",)), item(BIG)],
        [
            *(row(TOWN_HALL, level, {}) for level in (1, 2, 3)),
            row(BIG, 1, {}),
            row(BIG, 2, {"gold": 4000}),
        ],
        [holds(TOWN_HALL, 2, 3000), holds(TOWN_HALL, 3, 5000)],
    )
    problem = compiled(pack, [(TOWN_HALL, 2), (BIG, 1)])
    big = next(task for task in problem.tasks if task.id == f"{BIG}:0:2")
    assert f"{TOWN_HALL}:0:3" in big.requires
    assert problem.storage_requires == {f"{BIG}:0:2": (f"{TOWN_HALL}:0:3",)}


def test_a_pack_cycle_without_storage_keeps_its_reason() -> None:
    pack = make_pack(
        [item(LOOP_A), item(LOOP_B)],
        [
            row(LOOP_A, 1, {}),
            row(LOOP_A, 2, {}, requires=[(LOOP_B, 2)]),
            row(LOOP_B, 1, {}),
            row(LOOP_B, 2, {}, requires=[(LOOP_A, 2)]),
        ],
        [],
    )
    problem = compiled(pack, [(LOOP_A, 1), (LOOP_B, 1)])
    assert {entry.reason for entry in problem.excluded} == {"missing_prerequisite"}


def storage_village() -> Problem:
    pack = make_pack(
        [item(TOWN_HALL, ("town_hall",)), item(STORE, ("storage",)), item(BIG)],
        [
            *(row(TOWN_HALL, level, {}) for level in (1, 2, 3)),
            row(STORE, 1, {}),
            row(STORE, 2, {}, duration_s=HOUR),
            row(BIG, 1, {}),
            row(BIG, 2, {"gold": 2500}),
        ],
        [holds(STORE, 1, 1000), holds(STORE, 2, 3000)],
    )
    return compiled(pack, [(TOWN_HALL, 2), (STORE, 1), (BIG, 1)])


def test_the_explanation_names_the_storage_first() -> None:
    problem = storage_village()
    durations = {task.id: task.duration_s for task in problem.tasks}
    plan = Plan(
        (
            Assignment(f"{STORE}:0:2", "builder", 0, NOW, NOW + durations[f"{STORE}:0:2"]),
            Assignment(f"{BIG}:0:2", "builder", 1, NOW + HOUR, NOW + HOUR + 600),
        ),
        "test",
        Proof(kind="heuristic", objective=0.0),
    )
    sim = simulate(problem, plan)
    assert sim.valid, sim.violations
    named = explain_plan(problem, plan, sim, {STORE: "Grenier"})
    reasons = named[f"{BIG}:0:2"]["why"]["reasons"]
    assert reasons[0]["code"] == "storage_required"
    assert reasons[0]["value"] == f"{STORE}:0:2"
    assert reasons[0]["message"] == (
        "Demande d'abord Grenier niveau 2 : son coût dépasse la capacité de stockage actuelle."
    )
    assert all(r["code"] != "storage_required" for r in named[f"{STORE}:0:2"]["why"]["reasons"])
    unnamed = explain_plan(problem, plan, sim)
    assert (
        f"Demande d'abord {STORE} niveau 2" in unnamed[f"{BIG}:0:2"]["why"]["reasons"][0]["message"]
    )


def test_the_town_hall_strategy_keeps_the_storage_requirement() -> None:
    problem = storage_village()
    rewritten = {task.id: task for task in town_hall_last(problem.tasks)}
    assert f"{STORE}:0:2" in rewritten[f"{BIG}:0:2"].requires


def test_the_input_hash_ignores_the_explanation_field() -> None:
    problem = storage_village()
    assert problem.storage_requires
    bare = dataclasses.replace(problem, storage_requires={})
    assert input_hash(problem, DEFAULT_OBJECTIVE, "rollout", "repro", 0) == input_hash(
        bare, DEFAULT_OBJECTIVE, "rollout", "repro", 0
    )
