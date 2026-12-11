"""Acceptance tests for T09: the manual input and the village state without resources. Frozen with
the task.

Guarantees:

- `PUT /api/villages/{id}/manual` answers 422 `invalid_manual_state` for each of these keys taken
  alone: `resources`, `farm_rate`, `storage_override`, for an event carrying `cost_pct`, and for
  the old gold pass as a free mapping (`gold_pass: {}` and `gold_pass: {"season": "x"}`).
- `GET /api/villages/{id}/manual` returns `village_id`, `builders_total`, `builder_base_builders`,
  `magic_items`, `events`, `source`, `updated_at`, and neither `resources`, `farm_rate` nor
  `storage_override`; an event returns exactly `label`, `start`, `end`, `lane`, `duration_pct`,
  `base`.
- `GET /api/villages/{id}/state` has no key `resources` any more and keeps `builders` and
  `builder_base_builders` with their provenance.
- `clashpilot.ingest.state` no longer exposes `Resource`, `HomeResource`, `BuilderResource`,
  `RESOURCES`, `BUILDER_RESOURCES`, `RESOURCES_OF`, `ManualResource`, `FarmRate`.
- The storage capacity is computed from the export and the pack only: on a village whose every
  storage is at its last level of the pack (no storage upgrade left, capacity C), a level whose
  cost exceeds C (raised through `PATCH .../levels/{level}` if needed) is left out
  `exceeds_storage` whatever the manual input.
- A manual duration event (`duration_pct: 50` on the lane `builder`) halves the duration of the
  builder tasks started during the event, for the village named by `base`.

Readings fixed here:

- "each key taken alone": the body of the `PUT` holds that key and nothing else, with a filled
  value and with an empty one (`{}`), except the event, sent as the only entry of `events` with
  every other event key valid. The gold pass is only checked through the two refused shapes: a
  later task gives it a strict schema, so the exact key list of `GET manual` is not pinned.
- "returns" the listed keys: they are all present, with the values the last `PUT` stored
  (`source` is `manual`, `updated_at` the clock of that `PUT`; `null` before any `PUT`). An event
  sent without `base` comes back with `base` `home`.
- "with their provenance": `builders` and `builder_base_builders` are each a `{value, status,
  source, as_of}` object; a typed count reads `confirmed` / `manual` at the instant of the `PUT`,
  an untyped one is estimated by the model (huts of the export for the home village).
- Storage: the shared pack `fictional_pack_v1.json` holds 3000 gold at storage level 1 and 9000 at
  level 2, two storages at town hall 2. The village below exports two storages at level 2 (C =
  18000 gold, no storage level nor instance left to build) and a town hall 2. Its town hall 3
  (5000 gold) fits; once corrected to 20000 gold it is listed in the plan's `excluded` with the
  reason `exceeds_storage`. "whatever the manual input": with each manual document below, and
  after a refused `PUT` of a huge `storage_override`. No case where a storage can still go up is
  read.
- Duration event: the fictional builder base village (`fictional_pack_builder_base.json`) has
  both villages; the event covers seven days from the plan's `now`. "halves": a planned task of
  lane `builder` of the named village starting in the event lasts half of its pack duration
  (rounded either way); in the other village, the same lane keeps the pack durations. Plans are
  computed with `rollout` (any engine applies the same simulator rules).
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from clashpilot.api.app import create_app
from clashpilot.settings import Settings

HOUR = 3600
DAY = 24 * HOUR

BACKEND = Path(__file__).resolve().parents[2]
FIXTURES = BACKEND / "tests" / "fixtures"
PACK_V1 = FIXTURES / "packs" / "fictional_pack_v1.json"
EXPORT_V1 = FIXTURES / "exports" / "fictional_export_2026-11.json"
PACK_BUILDER = FIXTURES / "packs" / "fictional_pack_builder_base.json"
EXPORT_BUILDER = FIXTURES / "exports" / "fictional_export_builder_base.json"

PROFILE = {
    "tz": "UTC",
    "weekly": [],
    "exceptions": [],
    "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
}

MANUAL_KEYS = {
    "village_id",
    "builders_total",
    "builder_base_builders",
    "magic_items",
    "events",
    "source",
    "updated_at",
}
GONE_MANUAL_KEYS = {"resources", "farm_rate", "storage_override"}
EVENT_KEYS = {"label", "start", "end", "lane", "duration_pct", "base"}
PROVENANCE_KEYS = {"value", "status", "source", "as_of"}
REMOVED_NAMES = (
    "Resource",
    "HomeResource",
    "BuilderResource",
    "RESOURCES",
    "BUILDER_RESOURCES",
    "RESOURCES_OF",
    "ManualResource",
    "FarmRate",
)


# --------------------------------------------------------------------------- HTTP helpers


def ok(response: Any, *statuses: int) -> Any:
    assert response.status_code in (statuses or (200,)), response.text
    return response.json()


def client(data_dir: Path, now: int) -> TestClient:
    data_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(data_dir=data_dir, frontend_dist=data_dir / "no-dist")
    return TestClient(create_app(settings, clock=lambda: now))


def activate(api: TestClient, pack_path: Path) -> dict[str, Any]:
    pack: dict[str, Any] = json.loads(pack_path.read_text(encoding="utf-8"))
    ok(api.post("/api/gamedata/packs", json=pack), 200, 201)
    ok(api.put(f"/api/gamedata/packs/{pack['pack_id']}/active"))
    return pack


def import_export(api: TestClient, body: bytes) -> str:
    found = ok(
        api.post(
            "/api/villages/import",
            content=body,
            headers={"content-type": "application/json"},
        ),
        200,
        201,
    )
    village_id: str = found["village_id"]
    return village_id


def event(label: str, start: int, end: int, **extra: Any) -> dict[str, Any]:
    """A manual event as this task stores it: no `cost_pct`."""
    return {
        "label": label,
        "start": start,
        "end": end,
        "lane": "builder",
        "duration_pct": 50,
        **extra,
    }


# =========================================================== the village of the shared export

V1_NOW = 1_794_136_792  # one hour after the export of `fictional_export_2026-11.json`


@pytest.fixture
def v1(tmp_path: Path) -> tuple[TestClient, str]:
    api = client(tmp_path / "data", V1_NOW)
    activate(api, PACK_V1)
    return api, import_export(api, EXPORT_V1.read_bytes())


REFUSED_BODIES: dict[str, dict[str, Any]] = {
    "resources": {"resources": {"gold": {"value": 1000, "status": "confirmed", "as_of": V1_NOW}}},
    "resources_empty": {"resources": {}},
    "farm_rate": {"farm_rate": {"gold": {"low": 100, "expected": 200, "high": 300}}},
    "farm_rate_empty": {"farm_rate": {}},
    "storage_override": {"storage_override": {"gold": 25_000_000}},
    "storage_override_empty": {"storage_override": {}},
    "event_cost_pct": {"events": [event("Remise fictive", V1_NOW, V1_NOW + DAY, cost_pct=80)]},
    "gold_pass_empty": {"gold_pass": {}},
    "gold_pass_season": {"gold_pass": {"season": "x"}},
}


@pytest.mark.parametrize("name", sorted(REFUSED_BODIES))
def test_put_manual_refuses_each_resource_key_alone(v1: tuple[TestClient, str], name: str) -> None:
    api, village = v1
    response = api.put(f"/api/villages/{village}/manual", json=REFUSED_BODIES[name])
    assert response.status_code == 422, (name, response.text)
    assert response.json()["detail"]["code"] == "invalid_manual_state", response.text


def test_put_manual_accepts_the_remaining_keys(v1: tuple[TestClient, str]) -> None:
    api, village = v1
    body = {
        "builders_total": 4,
        "builder_base_builders": 2,
        "magic_items": {"book_of_building": 1},
        "events": [event("Bonus fictif", V1_NOW, V1_NOW + DAY, base="builder")],
    }
    ok(api.put(f"/api/villages/{village}/manual", json=body))


def test_get_manual_returns_the_time_only_document(v1: tuple[TestClient, str]) -> None:
    api, village = v1
    first = event("Bonus fictif", V1_NOW, V1_NOW + DAY, base="builder")
    second = event("Sans village", V1_NOW + DAY, V1_NOW + 2 * DAY)
    body = {
        "builders_total": 4,
        "builder_base_builders": 2,
        "magic_items": {"book_of_building": 1},
        "events": [first, second],
    }
    ok(api.put(f"/api/villages/{village}/manual", json=body))

    got = ok(api.get(f"/api/villages/{village}/manual"))
    assert set(got) >= MANUAL_KEYS, got
    assert not GONE_MANUAL_KEYS & set(got), got
    assert got["village_id"] == village
    assert got["builders_total"] == 4
    assert got["builder_base_builders"] == 2
    assert got["magic_items"] == {"book_of_building": 1}
    assert got["source"] == "manual"
    assert got["updated_at"] == V1_NOW
    assert [set(one) for one in got["events"]] == [EVENT_KEYS, EVENT_KEYS], got["events"]
    assert got["events"] == [first, {**second, "base": "home"}]


def test_get_manual_before_any_put(v1: tuple[TestClient, str]) -> None:
    api, village = v1
    got = ok(api.get(f"/api/villages/{village}/manual"))
    assert set(got) >= MANUAL_KEYS, got
    assert not GONE_MANUAL_KEYS & set(got), got
    assert got["events"] == []
    assert got["updated_at"] is None


def test_put_manual_answers_the_same_document(v1: tuple[TestClient, str]) -> None:
    api, village = v1
    answer = ok(
        api.put(
            f"/api/villages/{village}/manual",
            json={"builders_total": 4, "events": [event("Bonus", V1_NOW, V1_NOW + DAY)]},
        )
    )
    assert set(answer) >= MANUAL_KEYS, answer
    assert not GONE_MANUAL_KEYS & set(answer), answer
    assert [set(one) for one in answer["events"]] == [EVENT_KEYS]


def test_state_has_no_resources_and_keeps_the_builders(v1: tuple[TestClient, str]) -> None:
    api, village = v1
    ok(
        api.put(
            f"/api/villages/{village}/manual",
            json={"builders_total": 4, "builder_base_builders": 2},
        )
    )
    state = ok(api.get(f"/api/villages/{village}/state"))
    assert "resources" not in state, sorted(state)
    assert state["builders"] == {
        "value": 4,
        "status": "confirmed",
        "source": "manual",
        "as_of": V1_NOW,
    }
    assert state["builder_base_builders"] == {
        "value": 2,
        "status": "confirmed",
        "source": "manual",
        "as_of": V1_NOW,
    }


def test_state_without_manual_input_estimates_the_builders(v1: tuple[TestClient, str]) -> None:
    api, village = v1
    state = ok(api.get(f"/api/villages/{village}/state"))
    assert "resources" not in state, sorted(state)
    for key in ("builders", "builder_base_builders"):
        assert set(state[key]) == PROVENANCE_KEYS, state[key]
        assert state[key]["status"] == "estimated", state[key]
        assert state[key]["source"] == "model", state[key]
    assert state["builders"]["value"] == 3  # the three huts of the export


@pytest.mark.parametrize("name", REMOVED_NAMES)
def test_state_module_no_longer_exposes_resource_names(name: str) -> None:
    module = importlib.import_module("clashpilot.ingest.state")
    assert not hasattr(module, name), f"clashpilot.ingest.state still exposes {name}"


# ================================================================ storage from export and pack

STORAGE_NOW = 1_800_000_000
STORAGE_VILLAGE = "FICTIF09S"
TOWN_HALL = 9000001
FULL_STORAGE_EXPORT = {
    "tag": f"#{STORAGE_VILLAGE}",
    "timestamp": STORAGE_NOW - HOUR,
    "buildings": [
        {"data": TOWN_HALL, "lvl": 2},
        {"data": 9000002, "lvl": 1, "cnt": 3},
        {"data": 9000003, "lvl": 2},
        {"data": 9000004, "lvl": 2, "cnt": 2},
        # Both storages town hall 2 allows, at the last level of the pack: 2 x 9000 gold.
        {"data": 9000005, "lvl": 2, "cnt": 2},
    ],
    "heroes": [{"data": 9000006, "lvl": 1}],
    "units": [{"data": 9000007, "lvl": 1}],
}
CAPACITY = 18_000

MANUAL_INPUTS: dict[str, dict[str, Any]] = {
    "builders": {"builders_total": 3},
    "builders_items_events": {
        "builders_total": 5,
        "builder_base_builders": 2,
        "magic_items": {"book_of_building": 2},
        "events": [event("Bonus fictif", STORAGE_NOW, STORAGE_NOW + 2 * DAY)],
    },
}


def storage_village(tmp_path: Path) -> tuple[TestClient, str, str]:
    api = client(tmp_path / "data", STORAGE_NOW)
    pack = activate(api, PACK_V1)
    village = import_export(api, json.dumps(FULL_STORAGE_EXPORT).encode("utf-8"))
    ok(api.put(f"/api/villages/{village}/schedule", json=PROFILE))
    return api, village, str(pack["pack_id"])


def excluded_reasons(api: TestClient, village: str) -> dict[tuple[int, int], str]:
    plan = ok(
        api.post(f"/api/villages/{village}/plans", json={"engine": "rollout", "horizon_days": 30}),
        201,
    )
    return {(row["data_id"], row["to_level"]): row["reason"] for row in plan["excluded"]}


def raise_town_hall_cost(api: TestClient, pack_id: str) -> None:
    ok(
        api.patch(
            f"/api/gamedata/packs/{pack_id}/items/{TOWN_HALL}/levels/3",
            json={"cost": {"gold": CAPACITY + 2000}},
        )
    )


@pytest.mark.parametrize("name", sorted(MANUAL_INPUTS))
def test_a_level_above_the_full_storage_is_excluded_whatever_the_manual_input(
    tmp_path: Path, name: str
) -> None:
    api, village, pack_id = storage_village(tmp_path)
    ok(api.put(f"/api/villages/{village}/manual", json=MANUAL_INPUTS[name]))

    assert (TOWN_HALL, 3) not in excluded_reasons(api, village)  # 5000 gold fits in C

    raise_town_hall_cost(api, pack_id)
    assert excluded_reasons(api, village).get((TOWN_HALL, 3)) == "exceeds_storage"


def test_a_storage_override_cannot_lift_the_capacity(tmp_path: Path) -> None:
    api, village, pack_id = storage_village(tmp_path)
    ok(api.put(f"/api/villages/{village}/manual", json={"builders_total": 3}))
    raise_town_hall_cost(api, pack_id)

    refused = api.put(
        f"/api/villages/{village}/manual",
        json={"builders_total": 3, "storage_override": {"gold": 1_000_000_000}},
    )
    assert refused.status_code == 422, refused.text
    assert refused.json()["detail"]["code"] == "invalid_manual_state"
    assert excluded_reasons(api, village).get((TOWN_HALL, 3)) == "exceeds_storage"


# ======================================================================= duration event per base

EVENT_NOW = 1_795_852_800  # 2026-11-28T08:00:00Z, the builder base export is one hour older
EVENT_END = EVENT_NOW + 7 * DAY
BASES = ("home", "builder")


def pack_durations() -> dict[tuple[int, int], int]:
    pack = json.loads(PACK_BUILDER.read_text(encoding="utf-8"))
    return {(row["data_id"], row["level"]): row["duration_s"] for row in pack["levels"]}


def builder_rows_in_event(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        row
        for row in plan["assignments"]
        if row["status"] == "planned"
        and row["lane"] == "builder"
        and EVENT_NOW <= row["start"] < EVENT_END
    ]


def to_level(row: dict[str, Any]) -> int:
    return int(str(row["task_id"]).split(":")[2])


@pytest.mark.parametrize("base", BASES)
def test_a_duration_event_halves_the_builder_tasks_of_its_base(tmp_path: Path, base: str) -> None:
    api = client(tmp_path / "data", EVENT_NOW)
    activate(api, PACK_BUILDER)
    village = import_export(api, EXPORT_BUILDER.read_bytes())
    manual = {
        "builders_total": 2,
        "builder_base_builders": 3,
        "events": [event("Semaine des bâtisseurs", EVENT_NOW, EVENT_END, base=base)],
    }
    ok(api.put(f"/api/villages/{village}/manual", json=manual))
    ok(api.put(f"/api/villages/{village}/schedule", json=PROFILE))
    durations = pack_durations()

    for planned_base in BASES:
        plan = ok(
            api.post(
                f"/api/villages/{village}/plans",
                json={"engine": "rollout", "horizon_days": 30, "base": planned_base},
            ),
            201,
        )
        rows = builder_rows_in_event(plan)
        assert rows, f"no builder task of {planned_base} starts during the event"
        for row in rows:
            full = durations[(row["data_id"], to_level(row))]
            lasted = row["end"] - row["start"]
            if planned_base == base:
                assert lasted in (full // 2, -(-full // 2)), (planned_base, row, full)
            else:
                assert lasted == full, (planned_base, row, full)
