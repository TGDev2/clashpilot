"""Acceptance tests for audit finding C04: a boost running in the village export reaches the plan
(SPEC ADR-A3). Frozen with the task.

The export key `boosts` holds the seconds left of each boost at the export time. The active ones
(a positive integer, `clocktower_cooldown` aside) are kept in `VillageSnapshot.boosts`, every plan
of such a snapshot warns `export_boost_active`, and `builder_boost` moves the end of the running
builder jobs of the home village forward when the active pack has the `builder_potion` rule.

Expected ends, with the rule of `fictional_pack_items.json` (x10 for 3600 s), an export at T and
`builder_boost: 1800` (1800 boosted seconds do the work of 18000):

- a job ending at T + 7200 is over within the boost: T + 720;
- a job ending at T + 36000 outlasts it and gains 1800 * 9 = 16200 s: T + 19800;
- a job ending at T + 86400 outlasts it too: T + 70200.

Plans are computed at T + 60, engine `rollout`, profile `repro`, resources farmed on demand, on a
schedule without sleep. A running job is read from the `frozen` assignments of the plan, by its
`data_id`.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from clashpilot.api.app import create_app
from clashpilot.ingest.export import parse_export
from clashpilot.settings import Settings

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
ITEMS_PACK = FIXTURES / "packs" / "fictional_pack_items.json"
BUILDER_PACK = FIXTURES / "packs" / "fictional_pack_builder_base.json"
BUILDER_EXPORT = FIXTURES / "exports" / "fictional_export_builder_base.json"

T = 1_794_211_200  # 2026-11-09T08:00:00Z
NOW = T + 60

WARNING = "export_boost_active"
SNAPSHOT_WARNING = "Un boost est actif : les timers peuvent être faussés."

# Ids of the items pack. The mortar and the storage are on the builder lane, the spell on the lab.
TOWN_HALL = 9000001
HUT = 9000002
LAB = 9000003
CANNON = 9000004
STORAGE = 9000005
TROOP = 9000007
MORTAR = 9000008
SPELL = 9000009

# Ids of the builder base pack: one home job, then the jobs of the builder village.
BB_HOME_JOB = 9300004  # builder lane, 86400 s left in the export
BB_JOBS = {
    9400004: 86400,  # builder lane
    9400005: 172800,  # builder lane
    9400006: 10800,  # lab lane
    9400007: 259200,  # builder lane
}

PLAN: dict[str, Any] = {"engine": "rollout", "profile": "repro", "farm_mode": "on_demand"}
AWAKE: dict[str, Any] = {
    "tz": "UTC",
    "weekly": [],
    "exceptions": [],
    "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
}

BOOSTED = {"builder_boost": 1800}


def load(path: Path) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return document


def home_export(
    boosts: Mapping[str, Any] | None,
    *,
    mortars: tuple[int, ...] = (7200,),
    extra: int | None = None,
    spell: int | None = None,
) -> dict[str, Any]:
    """Two builders; one running mortar per timer, a storage built by the extra worker with the
    timer `extra`, a spell research with the timer `spell`."""
    buildings: list[dict[str, Any]] = [
        {"data": TOWN_HALL, "lvl": 2},
        {"data": HUT, "lvl": 1, "cnt": 2},
        {"data": LAB, "lvl": 1},
        {"data": CANNON, "lvl": 2},
        *({"data": MORTAR, "lvl": 1, "timer": timer} for timer in mortars),
    ]
    if extra is not None:
        buildings.append({"data": STORAGE, "lvl": 1, "timer": extra, "extra": True})
    research: dict[str, Any] = {"data": SPELL, "lvl": 1}
    if spell is not None:
        research["timer"] = spell
    document: dict[str, Any] = {
        "tag": "#FICTIFBOOST",
        "timestamp": T,
        "buildings": buildings,
        "units": [{"data": TROOP, "lvl": 1}],
        "spells": [research],
    }
    if boosts is not None:
        document["boosts"] = dict(boosts)
    return document


def ok(response: Any, *codes: int) -> Any:
    assert response.status_code in (codes or (200,)), response.text
    return response.json()


def make_village(
    tmp_path: Path, export: Mapping[str, Any], pack: Mapping[str, Any]
) -> tuple[TestClient, str]:
    """The app 60 s after the export, with `pack` active, `export` imported and a schedule."""
    now = int(export["timestamp"]) + 60
    settings = Settings(data_dir=tmp_path, frontend_dist=tmp_path / "no-dist")
    client = TestClient(create_app(settings, clock=lambda: now))
    ok(client.post("/api/gamedata/packs", json=dict(pack)), 200, 201)
    ok(client.put(f"/api/gamedata/packs/{pack['pack_id']}/active"))
    imported = ok(
        client.post(
            "/api/villages/import",
            content=json.dumps(export).encode("utf-8"),
            headers={"content-type": "application/json"},
        ),
        200,
        201,
    )
    url = f"/api/villages/{imported['village_id']}"
    ok(client.put(f"{url}/schedule", json=AWAKE))
    return client, url


def post_plan(client: TestClient, url: str, base: str = "home") -> dict[str, Any]:
    body = dict(PLAN) if base == "home" else {**PLAN, "base": base}
    plan: dict[str, Any] = ok(client.post(f"{url}/plans", json=body), 201)
    return plan


def home_plan(
    tmp_path: Path, export: Mapping[str, Any], pack: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    client, url = make_village(tmp_path, export, pack or load(ITEMS_PACK))
    return post_plan(client, url)


def running_ends(plan: Mapping[str, Any]) -> dict[int, list[int]]:
    """data_id -> the ends of its running jobs (`frozen` assignments), in seconds after the
    export time of the home exports."""
    ends: dict[int, list[int]] = {}
    for row in plan["assignments"]:
        if row["status"] == "frozen":
            ends.setdefault(row["data_id"], []).append(row["end"] - T)
    return {data_id: sorted(found) for data_id, found in ends.items()}


# --------------------------------------------------------------------------- the parsed snapshot


def boosts_of(boosts: Any = None, *, absent: bool = False) -> dict[str, Any]:
    document: dict[str, Any] = {"tag": "#FICTIFBOOST", "timestamp": T}
    if not absent:
        document["boosts"] = boosts
    snapshot = parse_export(document, NOW)
    assert hasattr(snapshot, "boosts"), "VillageSnapshot has no field `boosts`"
    return dict(snapshot.boosts)


def test_parse_export_keeps_the_active_boosts() -> None:
    read = boosts_of({"builder_boost": 1800, "lab_boost": 600, "clocktower_cooldown": 73124})
    assert read == {"builder_boost": 1800, "lab_boost": 600}


@pytest.mark.parametrize(
    "value",
    [0, -5, True, False, "1800", 12.5, None],
    ids=["zero", "negative", "true", "false", "text", "fraction", "null"],
)
def test_parse_export_keeps_only_positive_integer_boosts(value: Any) -> None:
    assert boosts_of({"builder_boost": value, "lab_boost": 600}) == {"lab_boost": 600}


def test_parse_export_without_boosts_gives_none() -> None:
    assert boosts_of(absent=True) == {}


@pytest.mark.parametrize(
    "boosts", [{}, {"clocktower_cooldown": 73124}], ids=["empty", "clocktower-only"]
)
def test_parse_export_with_no_active_boost_gives_none(boosts: dict[str, int]) -> None:
    assert boosts_of(boosts) == {}


def test_the_snapshot_warning_text_is_unchanged_next_to_the_boosts() -> None:
    snapshot = parse_export(home_export(BOOSTED), NOW)
    assert SNAPSHOT_WARNING in snapshot.warnings
    assert boosts_of(BOOSTED) == BOOSTED


# --------------------------------------------------------------------------- the plan warning


@pytest.mark.parametrize(
    "boosts",
    [
        {"builder_boost": 1800},
        # Over at T + 30, before the plan computed at T + 60.
        {"builder_boost": 30},
        {"lab_boost": 600},
        {"builder_boost": 1800, "lab_boost": 600, "clocktower_cooldown": 73124},
    ],
    ids=["running", "over-before-now", "other-key", "several"],
)
def test_a_plan_of_a_boosted_export_warns_once(tmp_path: Path, boosts: dict[str, int]) -> None:
    client, url = make_village(tmp_path, home_export(boosts), load(ITEMS_PACK))
    plan = post_plan(client, url)
    assert plan["warnings"].count(WARNING) == 1, plan["warnings"]
    latest = ok(client.get(f"{url}/plans/latest"))
    assert latest["warnings"].count(WARNING) == 1, latest["warnings"]


@pytest.mark.parametrize("base", ["home", "builder"])
def test_a_plan_of_either_base_warns(tmp_path: Path, base: str) -> None:
    export = {**load(BUILDER_EXPORT), "boosts": BOOSTED}
    client, url = make_village(tmp_path, export, load(BUILDER_PACK))
    plan = post_plan(client, url, base)
    assert plan["warnings"].count(WARNING) == 1, plan["warnings"]


@pytest.mark.parametrize(
    "boosts",
    [None, {}, {"clocktower_cooldown": 73124}],
    ids=["no-boosts", "empty", "clocktower-only"],
)
def test_a_plan_without_active_boost_does_not_warn(
    tmp_path: Path, boosts: dict[str, int] | None
) -> None:
    plan = home_plan(tmp_path, home_export(boosts))
    assert WARNING not in plan["warnings"], plan["warnings"]


# --------------------------------------------------------------------------- the running jobs


def test_a_job_over_within_the_boost_ends_ten_times_sooner(tmp_path: Path) -> None:
    plan = home_plan(tmp_path, home_export(BOOSTED, mortars=(7200,)))
    assert running_ends(plan) == {MORTAR: [720]}


def test_a_job_outlasting_the_boost_gains_the_boosted_time(tmp_path: Path) -> None:
    plan = home_plan(tmp_path, home_export(BOOSTED, mortars=(36000,)))
    assert running_ends(plan) == {MORTAR: [19800]}


@pytest.mark.parametrize(
    ("timer", "end"), [(7200, 720), (36000, 19800)], ids=["within", "outlasting"]
)
def test_a_job_of_the_extra_worker_is_shortened_alike(tmp_path: Path, timer: int, end: int) -> None:
    plan = home_plan(tmp_path, home_export(BOOSTED, mortars=(86400,), extra=timer))
    assert running_ends(plan) == {MORTAR: [70200], STORAGE: [end]}


@pytest.mark.parametrize(
    "boosts",
    [None, {"clocktower_cooldown": 73124}],
    ids=["no-boosts", "clocktower-only"],
)
def test_without_builder_boost_the_ends_are_those_of_the_export(
    tmp_path: Path, boosts: dict[str, int] | None
) -> None:
    export = home_export(boosts, mortars=(7200, 36000), extra=50000, spell=36000)
    plan = home_plan(tmp_path, export)
    assert running_ends(plan) == {MORTAR: [7200, 36000], STORAGE: [50000], SPELL: [36000]}


def test_without_the_potion_rule_no_end_changes_but_the_plan_warns(tmp_path: Path) -> None:
    pack = load(ITEMS_PACK)
    del pack["rules"]["builder_potion"]
    export = home_export(BOOSTED, mortars=(7200, 36000), extra=50000, spell=36000)
    plan = home_plan(tmp_path, export, pack)
    assert running_ends(plan) == {MORTAR: [7200, 36000], STORAGE: [50000], SPELL: [36000]}
    assert plan["warnings"].count(WARNING) == 1, plan["warnings"]


def test_another_boost_key_changes_no_end(tmp_path: Path) -> None:
    export = home_export({"lab_boost": 1800}, mortars=(7200, 36000), extra=50000, spell=36000)
    plan = home_plan(tmp_path, export)
    assert running_ends(plan) == {MORTAR: [7200, 36000], STORAGE: [50000], SPELL: [36000]}
    assert plan["warnings"].count(WARNING) == 1, plan["warnings"]


def test_the_jobs_of_the_builder_base_are_never_shortened(tmp_path: Path) -> None:
    pack = load(BUILDER_PACK)
    pack["rules"] = {
        "builder_potion": {"duration_multiplier": 10, "duration_s": 3600, "source": "s1"}
    }
    export = {**load(BUILDER_EXPORT), "boosts": BOOSTED}
    exported_at = export["timestamp"]
    client, url = make_village(tmp_path, export, pack)

    def ends(plan: Mapping[str, Any]) -> dict[int, int]:
        return {
            row["data_id"]: row["end"] - exported_at
            for row in plan["assignments"]
            if row["status"] == "frozen"
        }

    # The rule is at work in this village: its home job is shortened.
    assert ends(post_plan(client, url, "home")) == {BB_HOME_JOB: 70200}
    assert ends(post_plan(client, url, "builder")) == BB_JOBS
