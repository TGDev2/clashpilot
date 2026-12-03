"""Acceptance tests for E38: priority to the longest remaining chain when a lane bounds the date.

SPEC finding 2 and ADR-G3. When `critical_path` is true and the work of one lane fixes the date of
the next town hall (`bound.kind == "work"`), every task of that lane is critical, so today they all
get the same boost and the value/duration rule picks the short tasks first: the hero waits and the
date slips. With the new priority, the tasks of that lane are ordered by the length of the longest
chain that remains behind them (effective durations), through `Task.value` only, like
`composition_first`: no field is added to `Objective`, `strategies.json` is unchanged and the
engines hold no logic of their own. The floats (`float_s`, `critical`) of `recommendations/now` use
the plan's `town_hall_skip_lanes`, as `critical-path` does with its `skip_lanes` parameter. Frozen
with the task.

Shapes that the task text leaves open are fixed here:

- the fixture is a fictional pack and export built below (no file): two builders (huts), one of
  them busy with a running upgrade of a forge until 60 h after `NOW`; a hero at level 1 whose
  levels 2, 3, 4 (H1 -> H2 -> H3) take 24 h each; ten short buildings (category `defense`) whose
  level 2 takes 2 h and unlocks nothing; a town hall upgrade (48 h) that requires the hero's
  level 4 and the ten buildings; a lab research chain of three 10-day levels (longer than all the
  builder work). Resources are plentiful, the schedule is always available (no sleep). Every plan
  uses engine `rollout`, profile `repro` and `town_hall_skip_lanes: ["lab"]`, so the builder lane
  is the work bound (`GET .../critical-path?skip_lanes=lab` says `{"kind": "work", "lane":
  "builder"}`), as on the real village of the finding;
- "the remaining chain" of a builder task, by hand: H1 72 h, H2 48 h, H3 24 h, a short building
  2 h (`CHAIN_S`). "Ordered by it" reads: a builder task never starts while a builder task with a
  strictly longer chain is ready (its requirements ended) and not yet started;
- "the first instant a builder is free" is read from the plan: the first instant from the plan's
  `now` at which the running jobs of the export (status `frozen`) hold fewer slots than the two
  builders. Here it is `NOW`;
- the plan requests are four (`REQUESTS`): no strategy, `defense` (the short buildings worth
  x1.5: today's plan without the option starts all ten before H1), `finish_th` (the strategy of the
  real village) and `defense` with `composition: [lab troop]`, `composition_first` and
  `farm_mode: "on_demand"` (the combination of the real village). The old plan delaying H1 is
  checked on `defense`, the one request where today's plan without the option does it; the end of
  the current level is compared on every request, and must be strictly earlier on `defense`;
- "the current level" is the builder tasks other than the town hall (`CURRENT`): the current set
  of `critical-path?skip_lanes=lab`, the lab being skipped; the running forge is counted too;
- "today's assignments" with `critical_path` false are those the code gave before E38, recorded
  below (`TODAY_*`), compared as `(task_id, lane, lane_slot, start - NOW, end - NOW, status)`;
- "no builder task has its float computed against the lab": in `recommendations/now` of a plan
  with `town_hall_skip_lanes: ["lab"]`, each action's `float_s` is the float of its task in
  `GET .../critical-path?skip_lanes=lab` (null for a lab task, which that route does not list) and
  `critical` is `float_s <= 300`. Today they are computed without skipped lane: the hero's first
  level shows a float of 25 days (the lab's end) instead of 0. `critical-path` without a
  `skip_lanes` parameter keeps its E23 meaning (no lane skipped); it is not read here.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import clashpilot.planning  # noqa: F401  (registers the engines)
from clashpilot.api.app import create_app
from clashpilot.planning.objective import Objective
from clashpilot.settings import Settings

HOUR = 3600
DAY = 24 * HOUR
CRITICAL_FLOAT_S = 300

BACKEND = Path(__file__).resolve().parents[2]
STRATEGIES = BACKEND / "src" / "clashpilot" / "planning" / "strategies.json"
STRATEGIES_SHA256 = "503be85f5b2b6b0d06fcdefbe14e533014ff0d6acda2d43bcad386c1faa72cc9"

NOW = 1_795_766_400  # 2026-11-27T08:00:00Z
EXPORTED_AT = NOW - HOUR
VILLAGE = "FICTIFCHAIN"
PACK_ID = "fictional-test-pack-chain"
BUILDERS = 2

TOWN_HALL = 9380001
HUT = 9380002
LAB = 9380003
HERO = 9380004
FORGE = 9380005
TROOP = 9380006
SHORTS = tuple(range(9380010, 9380020))


def task(data_id: int, level: int) -> str:
    return f"{data_id}:0:{level}"


TOWN_HALL_TASK = task(TOWN_HALL, 2)
H1, H2, H3 = (task(HERO, level) for level in (2, 3, 4))
SHORT_TASKS = tuple(task(data_id, 2) for data_id in SHORTS)
FORGE_TASK = task(FORGE, 2)
LAB_TASKS = tuple(task(TROOP, level) for level in (2, 3, 4))
CURRENT = {H1, H2, H3, FORGE_TASK, *SHORT_TASKS}
CHAIN_S = {H1: 3 * DAY, H2: 2 * DAY, H3: DAY, **{name: 2 * HOUR for name in SHORT_TASKS}}
REQUIRES = {H2: (H1,), H3: (H2,)}

ENGINE = {"engine": "rollout", "profile": "repro", "town_hall_skip_lanes": ["lab"]}
REQUESTS: dict[str, dict[str, Any]] = {
    "plain": {},
    "defense": {"strategy": "defense"},
    "finish_th": {"strategy": "finish_th"},
    "combined": {
        "strategy": "defense",
        "composition": [TROOP],
        "composition_first": True,
        "farm_mode": "on_demand",
    },
}
OBJECTIVE_FIELDS = (
    "value",
    "goal",
    "idle",
    "night",
    "logins",
    "spill",
    "perturbation",
    "preferred",
)

# (task_id, lane, lane_slot, start - NOW, end - NOW, status) given by the code before E38, with
# `critical_path` false. `finish_th` gives the plan without strategy, the combination the
# `defense` one.
Row = tuple[str, str, int, int, int, str]
TODAY_PLAIN: list[Row] = [
    ("9380001:0:2", "builder", 0, 273600, 446400, "planned"),
    ("9380004:0:2", "builder", 1, 0, 86400, "planned"),
    ("9380004:0:3", "builder", 1, 86400, 172800, "planned"),
    ("9380004:0:4", "builder", 1, 172800, 259200, "planned"),
    ("9380005:0:2", "builder", 0, -84000, 216000, "frozen"),
    ("9380006:0:2", "lab", 0, 0, 864000, "planned"),
    ("9380006:0:3", "lab", 0, 864000, 1728000, "planned"),
    ("9380006:0:4", "lab", 0, 1728000, 2592000, "planned"),
    ("9380010:0:2", "builder", 0, 216000, 223200, "planned"),
    ("9380011:0:2", "builder", 0, 223200, 230400, "planned"),
    ("9380012:0:2", "builder", 0, 230400, 237600, "planned"),
    ("9380013:0:2", "builder", 0, 237600, 244800, "planned"),
    ("9380014:0:2", "builder", 0, 244800, 252000, "planned"),
    ("9380015:0:2", "builder", 0, 252000, 259200, "planned"),
    ("9380016:0:2", "builder", 0, 259200, 266400, "planned"),
    ("9380017:0:2", "builder", 1, 259200, 266400, "planned"),
    ("9380018:0:2", "builder", 0, 266400, 273600, "planned"),
    ("9380019:0:2", "builder", 1, 266400, 273600, "planned"),
]
TODAY_DEFENSE: list[Row] = [
    ("9380001:0:2", "builder", 0, 331200, 504000, "planned"),
    ("9380004:0:2", "builder", 1, 72000, 158400, "planned"),
    ("9380004:0:3", "builder", 1, 158400, 244800, "planned"),
    ("9380004:0:4", "builder", 0, 244800, 331200, "planned"),
    ("9380005:0:2", "builder", 0, -84000, 216000, "frozen"),
    ("9380006:0:2", "lab", 0, 0, 864000, "planned"),
    ("9380006:0:3", "lab", 0, 864000, 1728000, "planned"),
    ("9380006:0:4", "lab", 0, 1728000, 2592000, "planned"),
    ("9380010:0:2", "builder", 1, 0, 7200, "planned"),
    ("9380011:0:2", "builder", 1, 7200, 14400, "planned"),
    ("9380012:0:2", "builder", 1, 14400, 21600, "planned"),
    ("9380013:0:2", "builder", 1, 21600, 28800, "planned"),
    ("9380014:0:2", "builder", 1, 28800, 36000, "planned"),
    ("9380015:0:2", "builder", 1, 36000, 43200, "planned"),
    ("9380016:0:2", "builder", 1, 43200, 50400, "planned"),
    ("9380017:0:2", "builder", 1, 50400, 57600, "planned"),
    ("9380018:0:2", "builder", 1, 57600, 64800, "planned"),
    ("9380019:0:2", "builder", 1, 64800, 72000, "planned"),
]
TODAY = {
    "plain": TODAY_PLAIN,
    "defense": TODAY_DEFENSE,
    "finish_th": TODAY_PLAIN,
    "combined": TODAY_DEFENSE,
}


# --------------------------------------------------------------------------- fixture documents


def _item(
    data_id: int, name: str, kind: str, lane: str, category: str, *tags: str
) -> dict[str, Any]:
    return {
        "data_id": data_id,
        "name": name,
        "kind": kind,
        "village": "home",
        "lane": lane,
        "category": category,
        "tags": list(tags),
        "max_count_by_th": {"1": BUILDERS if data_id == HUT else 1},
    }


def _level(
    data_id: int,
    level: int,
    duration_s: int,
    cost: dict[str, int],
    requires: tuple[tuple[int, int], ...] = (),
) -> dict[str, Any]:
    return {
        "data_id": data_id,
        "level": level,
        "duration_s": duration_s,
        "cost": cost,
        "requires": [{"data_id": item, "level": lvl} for item, lvl in requires],
        "source": "s1",
    }


def pack_doc() -> dict[str, Any]:
    items = [
        _item(TOWN_HALL, "Beffroi des chaînes", "building", "builder", "town_hall", "town_hall"),
        _item(HUT, "Cabane des chaînes", "building", "none", "builder_hut", "builder_hut"),
        _item(LAB, "Atelier des chaînes", "building", "builder", "laboratory", "laboratory"),
        _item(HERO, "Gardien des chaînes", "hero", "builder", "hero", "hero"),
        _item(FORGE, "Forge des chaînes", "building", "builder", "resource"),
        _item(TROOP, "Arpenteur des chaînes", "troop", "lab", "troop"),
        *(
            _item(data_id, f"Tourelle des chaînes {number}", "building", "builder", "defense")
            for number, data_id in enumerate(SHORTS, start=1)
        ),
    ]
    town_hall_requires = ((HERO, 4), *((data_id, 2) for data_id in SHORTS))
    levels = [
        _level(TOWN_HALL, 1, 60, {"gold": 100}),
        _level(TOWN_HALL, 2, 2 * DAY, {"gold": 9000}, town_hall_requires),
        _level(HUT, 1, 60, {}),
        _level(LAB, 1, 60, {"elixir": 100}),
        _level(HERO, 1, 60, {"dark_elixir": 100}),
        *(_level(HERO, level, DAY, {"dark_elixir": 100}) for level in (2, 3, 4)),
        _level(FORGE, 1, 60, {"gold": 100}),
        _level(FORGE, 2, 300_000, {"gold": 1000}),
        _level(TROOP, 1, 60, {"elixir": 100}, ((LAB, 1),)),
        *(_level(TROOP, level, 10 * DAY, {"elixir": 500}, ((LAB, 1),)) for level in (2, 3, 4)),
    ]
    for data_id in SHORTS:
        levels += [
            _level(data_id, 1, 60, {"gold": 100}),
            _level(data_id, 2, 2 * HOUR, {"gold": 1000}),
        ]
    return {
        "schema_version": 1,
        "pack_id": PACK_ID,
        "game_version": "test-chain-0",
        "as_of": "2026-01-01",
        "fictional": True,
        "sources": [
            {
                "id": "s1",
                "label": "Source fictive de test",
                "url": "https://example.invalid/fictional-chain-pack",
                "retrieved_at": "2026-01-01",
                "license": "CC0-1.0",
            }
        ],
        "items": items,
        "levels": levels,
    }


def export_doc() -> dict[str, Any]:
    return {
        "tag": f"#{VILLAGE}",
        "timestamp": EXPORTED_AT,
        "buildings": [
            {"data": TOWN_HALL, "lvl": 1},
            {"data": HUT, "lvl": 1, "cnt": BUILDERS},
            {"data": LAB, "lvl": 1},
            # running: the forge's level 2 ends 60 h after NOW
            {"data": FORGE, "lvl": 1, "timer": 61 * HOUR},
            *({"data": data_id, "lvl": 1} for data_id in SHORTS),
        ],
        "units": [{"data": TROOP, "lvl": 1}],
        "heroes": [{"data": HERO, "lvl": 1}],
    }


def stock(value: int) -> dict[str, Any]:
    return {"value": value, "status": "confirmed", "as_of": NOW}


MANUAL = {
    "resources": {
        "gold": stock(1_000_000),
        "elixir": stock(1_000_000),
        "dark_elixir": stock(1_000_000),
    }
}
PROFILE = {
    "tz": "UTC",
    "weekly": [],
    "exceptions": [],
    "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
}


# --------------------------------------------------------------------------- HTTP fixture


def ok(response: Any, *codes: int) -> Any:
    assert response.status_code in (codes or (200,)), response.text
    return response.json()


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    settings = Settings(data_dir=tmp_path, frontend_dist=tmp_path / "no-dist")
    c = TestClient(create_app(settings, clock=lambda: NOW))
    ok(c.post("/api/gamedata/packs", json=pack_doc()), 200, 201)
    ok(c.put(f"/api/gamedata/packs/{PACK_ID}/active"))
    ok(
        c.post(
            "/api/villages/import",
            content=json.dumps(export_doc()).encode("utf-8"),
            headers={"content-type": "application/json"},
        ),
        200,
        201,
    )
    ok(c.put(f"/api/villages/{VILLAGE}/schedule", json=PROFILE))
    ok(c.put(f"/api/villages/{VILLAGE}/manual", json=MANUAL))
    return c


def plan(client: TestClient, request: str, *, critical: bool) -> dict[str, Any]:
    body: dict[str, Any] = {**ENGINE, **REQUESTS[request]}
    if critical:
        body["critical_path"] = True
    return ok(client.post(f"/api/villages/{VILLAGE}/plans", json=body), 200, 201)  # type: ignore[no-any-return]


def rows(document: dict[str, Any]) -> list[Row]:
    return sorted(
        (a["task_id"], a["lane"], a["lane_slot"], a["start"] - NOW, a["end"] - NOW, a["status"])
        for a in document["assignments"]
    )


def by_task(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {a["task_id"]: a for a in document["assignments"]}


def first_free_builder(document: dict[str, Any]) -> int:
    """First instant from the plan's now at which the running jobs leave a builder free."""
    frozen = [
        a for a in document["assignments"] if a["lane"] == "builder" and a["status"] == "frozen"
    ]
    start = document["now"]
    for t in sorted({start, *(a["end"] for a in frozen if a["end"] > start)}):
        if sum(1 for a in frozen if a["start"] <= t < a["end"]) < BUILDERS:
            return int(t)
    raise AssertionError("no builder is ever free")


def current_level_end(document: dict[str, Any]) -> int:
    assigned = by_task(document)
    assert set(assigned) >= CURRENT, sorted(CURRENT - set(assigned))
    return int(max(assigned[name]["end"] for name in CURRENT))


def critical_path_floats(client: TestClient) -> dict[str, Any]:
    document = ok(
        client.get(f"/api/villages/{VILLAGE}/critical-path", params={"skip_lanes": "lab"})
    )
    return document  # type: ignore[no-any-return]


# --------------------------------------------------------------------------- the fixture itself


def test_the_builder_work_bounds_the_date_once_the_lab_is_skipped(client: TestClient) -> None:
    path = critical_path_floats(client)
    assert path["bound"] == {"kind": "work", "lane": "builder"}, path["bound"]
    assert path["target"]["task_id"] == TOWN_HALL_TASK
    listed = {entry["task_id"] for entry in path["tasks"]}
    assert CURRENT - {FORGE_TASK} <= listed, sorted(CURRENT - listed)
    assert not listed.intersection(LAB_TASKS)


# --------------------------------------------------------------------------- criterion 1


@pytest.mark.parametrize("request_name", list(REQUESTS))
def test_longest_remaining_chain_goes_first_on_the_bounding_lane(
    client: TestClient, request_name: str
) -> None:
    """H1 starts at the first instant a builder is free, H2 and H3 at the end of the level before,
    and no builder task starts while a task with a longer remaining chain is ready and waiting."""
    document = plan(client, request_name, critical=True)
    assert document["critical_path"] is True
    assigned = by_task(document)
    free = first_free_builder(document)
    assert free == NOW
    assert assigned[H1]["start"] == free, (request_name, rows(document))
    assert assigned[H2]["start"] == assigned[H1]["end"], (request_name, rows(document))
    assert assigned[H3]["start"] == assigned[H2]["end"], (request_name, rows(document))

    def ready(name: str) -> Any:
        return max(
            [document["now"], *(assigned[required]["end"] for required in REQUIRES.get(name, ()))]
        )

    for name, chain in CHAIN_S.items():
        start = assigned[name]["start"]
        for other, longer in CHAIN_S.items():
            if longer > chain:
                waiting = ready(other) <= start < assigned[other]["start"]
                assert not waiting, (request_name, name, "starts before", other, rows(document))


# --------------------------------------------------------------------------- criterion 2


def test_without_the_option_a_short_task_starts_before_h1_with_a_builder_free(
    client: TestClient,
) -> None:
    document = plan(client, "defense", critical=False)
    assigned = by_task(document)
    free = first_free_builder(document)
    early = [
        name for name in SHORT_TASKS if free <= assigned[name]["start"] < assigned[H1]["start"]
    ]
    assert early, rows(document)
    assert assigned[H1]["start"] > free


# --------------------------------------------------------------------------- criterion 3


@pytest.mark.parametrize("request_name", list(REQUESTS))
def test_the_current_level_ends_no_later_than_without_the_option(
    client: TestClient, request_name: str
) -> None:
    without = current_level_end(plan(client, request_name, critical=False))
    with_option = current_level_end(plan(client, request_name, critical=True))
    assert with_option <= without, (request_name, with_option - NOW, without - NOW)


def test_the_current_level_ends_earlier_than_the_old_plan_that_delays_h1(
    client: TestClient,
) -> None:
    """On `defense`, the old plan ends the current level 92 h after now; following the hero chain
    from now leaves only the short buildings after the forge: it ends strictly earlier."""
    without = current_level_end(plan(client, "defense", critical=False))
    with_option = current_level_end(plan(client, "defense", critical=True))
    assert without - NOW == 92 * HOUR
    assert with_option < without, (with_option - NOW, without - NOW)


# --------------------------------------------------------------------------- criterion 4


def _floats(path: dict[str, Any]) -> dict[str, int]:
    return {entry["task_id"]: entry["float_s"] for entry in path["tasks"]}


def _recommended(client: TestClient) -> list[dict[str, Any]]:
    document = ok(client.get(f"/api/villages/{VILLAGE}/recommendations/now"))
    return [a for a in document["actions"] if a["action"] in ("start", "overdue")]


def test_recommendations_use_the_skip_lanes_of_the_plan(client: TestClient) -> None:
    """Plan without option nor strategy: H1 and the first lab research start now. H1's float is the
    one of `critical-path?skip_lanes=lab` (0, the builder lane bounds the date), not the 25 days
    left before the end of the lab; a lab research has no float at all."""
    plan(client, "plain", critical=False)
    floats = _floats(critical_path_floats(client))
    actions = _recommended(client)
    assert {a["task_id"] for a in actions} >= {H1, LAB_TASKS[0]}, actions
    for action in actions:
        expected = floats.get(action["task_id"])
        assert action["float_s"] == expected, (action["task_id"], action["float_s"], expected)
        assert action["critical"] is (expected is not None and expected <= CRITICAL_FLOAT_S)
    (hero,) = [a for a in actions if a["task_id"] == H1]
    assert hero["float_s"] == 0
    assert hero["critical"] is True
    (research,) = [a for a in actions if a["task_id"] == LAB_TASKS[0]]
    assert research["float_s"] is None
    assert research["critical"] is False


@pytest.mark.parametrize("request_name", ["defense", "combined"])
def test_no_builder_action_has_a_float_against_the_lab(
    client: TestClient, request_name: str
) -> None:
    plan(client, request_name, critical=True)
    lab_end = NOW + 30 * DAY
    for action in _recommended(client):
        if action["lane"] == "builder":
            assert action["float_s"] is not None, action
            assert action["float_s"] <= CRITICAL_FLOAT_S, action
            assert action["critical"] is True, action
        else:
            assert action["float_s"] is None, action
        if action["float_s"] is not None:
            assert action["end"] + action["float_s"] < lab_end, action


def test_critical_path_with_skip_lanes_gives_builder_floats_against_the_builder_work(
    client: TestClient,
) -> None:
    path = critical_path_floats(client)
    set_finish = path["set_finish"]["value"]
    assert set_finish < NOW + 30 * DAY, set_finish - NOW
    builder = [entry for entry in path["tasks"] if entry["lane"] == "builder"]
    assert {entry["task_id"] for entry in builder} >= CURRENT - {FORGE_TASK}
    for entry in builder:
        if entry["task_id"] == TOWN_HALL_TASK:
            continue
        assert entry["float_s"] == 0, entry
        assert entry["critical"] is True, entry


# --------------------------------------------------------------------------- criterion 5


@pytest.mark.parametrize("request_name", list(REQUESTS))
def test_without_the_option_the_assignments_are_today_s(
    client: TestClient, request_name: str
) -> None:
    document = plan(client, request_name, critical=False)
    assert document["critical_path"] is False
    assert rows(document) == TODAY[request_name]


def test_objective_has_no_new_field() -> None:
    assert tuple(field.name for field in dataclasses.fields(Objective)) == OBJECTIVE_FIELDS


def test_strategies_json_is_unchanged() -> None:
    loaded = json.loads(STRATEGIES.read_text(encoding="utf-8"))
    canonical = json.dumps(loaded, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert hashlib.sha256(canonical.encode("utf-8")).hexdigest() == STRATEGIES_SHA256
