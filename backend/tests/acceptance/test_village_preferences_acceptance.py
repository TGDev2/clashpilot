"""Acceptance tests for E35: plan preferences stored per village and per base (SPEC ADR-F2).
Frozen with the task.

"Calculer mon plan" posts `{}` (frozen E13 contract), so the choices made on the strategy page
were lost at the next plan. The server now keeps them: `GET/PUT
/api/villages/{village_id}/preferences?base=` (base `home` by default, or `builder`) reads and
replaces one document per (village, base), and `POST .../plans` fills every key its body lacks
from the preferences of the plan's base.

Shapes that the task text leaves open are fixed here:

- The document is a JSON object holding any subset of the six keys `farm_mode`, `strategy`,
  `composition`, `critical_path`, `town_hall_skip_lanes`, `composition_first`. GET answers the
  stored document as PUT received it (only the keys it held, no default filled in), `{}` when
  nothing is stored; PUT answers 200 with the stored document.
- A village is known once an export of it was imported; GET of another one is 404
  `village_not_found`. A `base` other than `home` / `builder` is 422 `invalid_request`.
- A refused PUT (any 422) leaves the stored document unchanged.
- "validated as in POST plans": a value that `POST plans` refuses in its body is refused by PUT
  with the same code (`invalid_request` for a wrong type or literal, `unknown_strategy` for a
  strategy absent from `GET /api/meta/strategies`). A skipped lane the compiled problem does not
  know is `unknown_lane` in `POST plans`, a check that needs the compiled problem: PUT may refuse
  it with that code, or store it and then `POST plans` refuses it with that code.
- "a key present in the body wins": presence is what counts, so a body key holding its default
  value (`critical_path: false`, `composition: []`, `strategy: null`) beats the preference.
- "the stored params are the resolved values": the plan computed from the preferences is the plan
  of the same request with those values written in its body, field for field (`plan_id` aside),
  and so are its stored params (`plans.params`).
- The table is new, created by a migration file numbered after `0010_plan_base.sql`, with the
  primary key `(village_id, base)`.

Every plan runs engine `rollout`, profile `repro`, except the literal `{}` bodies of criterion 4
(the server defaults, with the solver capped at 2 s). Home village: the E34 fixture (pack
`fictional_pack_critical.json`, export `fictional_export_critical.json`, small typed stock, no
income), whose plan today is `TODAY_SMALL`. Both bases: the E30 fixture (pack
`fictional_pack_builder_base.json`, export `fictional_export_builder_base.json`).
"""

from __future__ import annotations

import dataclasses
import json
import re
import sqlite3
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import clashpilot.planning  # noqa: F401  (registers the engines)
from clashpilot.api.app import create_app
from clashpilot.settings import Settings

HOUR = 3600

BACKEND = Path(__file__).resolve().parents[2]
FIXTURES = BACKEND / "tests" / "fixtures"
MIGRATIONS_DIR = BACKEND / "src" / "clashpilot" / "storage" / "migrations"
CRITICAL_PACK = FIXTURES / "packs" / "fictional_pack_critical.json"
CRITICAL_EXPORT = FIXTURES / "exports" / "fictional_export_critical.json"
BUILDER_PACK = FIXTURES / "packs" / "fictional_pack_builder_base.json"
BUILDER_EXPORT = FIXTURES / "exports" / "fictional_export_builder_base.json"
MIGRATIONS_BEFORE_E35 = {
    "0001_gamedata.sql",
    "0002_pack_overrides.sql",
    "0003_villages.sql",
    "0004_manual_state.sql",
    "0005_schedule.sql",
    "0006_plans.sql",
    "0007_journal.sql",
    "0008_scenarios.sql",
    "0009_manual_history.sql",
    "0010_plan_base.sql",
}

NOW = 1_795_766_400  # 2026-11-27T08:00:00Z
VILLAGE = "FICTIFCRIT"  # the village of the critical export
BB_NOW = 1_795_852_800  # 2026-11-28T08:00:00Z
BB_VILLAGE = "FICTIFOUVR"  # the village of the builder base export
UNKNOWN_VILLAGE = "FICTIFNULLE"

LAB_TROOP = 9200007  # a lab item of the critical pack
GRUNT = 9400006  # a star laboratory troop of the builder base pack

ENGINE = {"engine": "rollout", "profile": "repro"}
KEYS = {
    "farm_mode",
    "strategy",
    "composition",
    "critical_path",
    "town_hall_skip_lanes",
    "composition_first",
}
# Every key, none at its default value.
FULL: dict[str, Any] = {
    "farm_mode": "on_demand",
    "strategy": "defense",
    "composition": [LAB_TROOP],
    "critical_path": True,
    "town_hall_skip_lanes": ["lab"],
    "composition_first": True,
}
# Every key at the value `POST plans` gives it when the body lacks it.
DEFAULTS: dict[str, Any] = {
    "farm_mode": "tracked",
    "strategy": None,
    "composition": [],
    "critical_path": False,
    "town_hall_skip_lanes": [],
    "composition_first": False,
}

# (task_id, lane, lane_slot, start - now, end - now, status) of today's home plan (E34).
Row = tuple[str, str, int, int, int, str]
TODAY_SMALL: list[Row] = [
    ("9200004:0:2", "builder", 0, 0, 518400, "planned"),
    ("9200005:0:2", "builder", 1, 0, 86400, "planned"),
    ("9200007:0:2", "lab", 0, 0, 86400, "planned"),
]


# --------------------------------------------------------------------------- fixture documents


def stock(value: int, as_of: int = NOW) -> dict[str, Any]:
    return {"value": value, "status": "confirmed", "as_of": as_of}


# Enough for three tasks, no farm rate: today's tracked plan stops there.
SMALL: dict[str, Any] = {
    "resources": {"gold": stock(1000), "elixir": stock(600), "dark_elixir": stock(200)}
}
BB_MANUAL: dict[str, Any] = {
    "resources": {
        name: stock(amount, BB_NOW)
        for name, amount in (
            ("gold", 50_000),
            ("elixir", 50_000),
            ("builder_gold", 100_000),
            ("builder_elixir", 100_000),
        )
    }
}
PROFILE: dict[str, Any] = {
    "tz": "UTC",
    "weekly": [],
    "exceptions": [],
    "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
}


def load(path: Path) -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return doc


# --------------------------------------------------------------------------- HTTP fixture


class Clock:
    def __init__(self, now: int) -> None:
        self.now = now

    def __call__(self) -> int:
        return self.now


@dataclasses.dataclass
class Village:
    client: TestClient
    data_dir: Path
    village_id: str
    clock: Clock

    def url(self, path: str) -> str:
        return f"/api/villages/{self.village_id}{path}"


def ok(response: Any, *codes: int) -> Any:
    assert response.status_code in (codes or (200,)), response.text
    return response.json()


def error_code(response: Any, status: int) -> str:
    assert response.status_code == status, response.text
    code: str = response.json()["detail"]["code"]
    return code


def app_client(data_dir: Path, clock: Clock, **overrides: Any) -> TestClient:
    settings = Settings(data_dir=data_dir, frontend_dist=data_dir / "no-dist", **overrides)
    return TestClient(create_app(settings, clock=clock))


def setup_village(
    client: TestClient,
    pack: dict[str, Any],
    export: dict[str, Any],
    village_id: str,
    manual: Mapping[str, Any] | None,
) -> None:
    ok(client.post("/api/gamedata/packs", json=pack), 200, 201)
    ok(client.put(f"/api/gamedata/packs/{pack['pack_id']}/active"))
    ok(
        client.post(
            "/api/villages/import",
            content=json.dumps(export).encode("utf-8"),
            headers={"content-type": "application/json"},
        ),
        200,
        201,
    )
    ok(client.put(f"/api/villages/{village_id}/schedule", json=PROFILE))
    if manual is not None:
        ok(client.put(f"/api/villages/{village_id}/manual", json=dict(manual)))


def home_village(
    tmp_path: Path, *, manual: Mapping[str, Any] | None = SMALL, **overrides: Any
) -> Village:
    """The E34 village (home base only); `manual` None = no manual input at all."""
    clock = Clock(NOW)
    client = app_client(tmp_path, clock, **overrides)
    export = load(CRITICAL_EXPORT)
    export["timestamp"] = NOW - HOUR
    setup_village(client, load(CRITICAL_PACK), export, VILLAGE, manual)
    return Village(client, tmp_path, VILLAGE, clock)


def both_bases_village(tmp_path: Path) -> Village:
    """The E30 village: a main village and a builder base."""
    clock = Clock(BB_NOW)
    client = app_client(tmp_path, clock)
    setup_village(client, load(BUILDER_PACK), load(BUILDER_EXPORT), BB_VILLAGE, BB_MANUAL)
    return Village(client, tmp_path, BB_VILLAGE, clock)


def restarted(v: Village, **overrides: Any) -> Village:
    """A new application on the same data directory."""
    return Village(app_client(v.data_dir, v.clock, **overrides), v.data_dir, v.village_id, v.clock)


def base_query(base: str | None) -> dict[str, str]:
    return {} if base is None else {"base": base}


def get_prefs(v: Village, base: str | None = None) -> dict[str, Any]:
    doc: dict[str, Any] = ok(v.client.get(v.url("/preferences"), params=base_query(base)))
    return doc


def put_prefs(v: Village, doc: Any, base: str | None = None) -> Any:
    return v.client.put(v.url("/preferences"), params=base_query(base), json=doc)


def store_prefs(v: Village, doc: Mapping[str, Any], base: str | None = None) -> None:
    assert ok(put_prefs(v, dict(doc), base)) == dict(doc)


def post_plan(v: Village, body: Mapping[str, Any]) -> dict[str, Any]:
    plan: dict[str, Any] = ok(v.client.post(v.url("/plans"), json=dict(body)), 201)
    return plan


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


def without_id(plan: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in plan.items() if key != "plan_id"}


def echoed(plan: Mapping[str, Any]) -> dict[str, Any]:
    return {key: plan[key] for key in KEYS}


# --------------------------------------------------------------------------- criterion 1: GET


@pytest.mark.parametrize("base", [None, "home", "builder"])
def test_get_without_stored_preferences_is_an_empty_document(
    tmp_path: Path, base: str | None
) -> None:
    v = both_bases_village(tmp_path)
    assert get_prefs(v, base) == {}


@pytest.mark.parametrize("base", [None, "home", "builder"])
def test_get_of_an_unknown_village_is_404_village_not_found(
    tmp_path: Path, base: str | None
) -> None:
    v = both_bases_village(tmp_path)
    response = v.client.get(f"/api/villages/{UNKNOWN_VILLAGE}/preferences", params=base_query(base))
    assert error_code(response, 404) == "village_not_found"


@pytest.mark.parametrize("method", ["GET", "PUT"])
@pytest.mark.parametrize("base", ["moon", "Home", ""])
def test_another_base_is_refused_with_invalid_request(
    tmp_path: Path, method: str, base: str
) -> None:
    v = both_bases_village(tmp_path)
    store_prefs(v, {"critical_path": True})
    kwargs: dict[str, Any] = {"params": {"base": base}}
    if method == "PUT":
        kwargs["json"] = {"strategy": "offense"}
    response = v.client.request(method, v.url("/preferences"), **kwargs)
    assert error_code(response, 422) == "invalid_request"
    assert get_prefs(v) == {"critical_path": True}
    assert get_prefs(v, "builder") == {}


def test_get_returns_the_stored_document_of_the_village_and_base(tmp_path: Path) -> None:
    v = both_bases_village(tmp_path)
    store_prefs(v, FULL)
    assert get_prefs(v) == FULL
    assert get_prefs(v, "home") == FULL
    assert get_prefs(v, "builder") == {}


def test_get_returns_only_the_stored_keys(tmp_path: Path) -> None:
    v = both_bases_village(tmp_path)
    store_prefs(v, {"strategy": "offense"}, "builder")
    assert get_prefs(v, "builder") == {"strategy": "offense"}


# --------------------------------------------------------------------------- criterion 2: PUT


def test_put_replaces_the_whole_document(tmp_path: Path) -> None:
    v = both_bases_village(tmp_path)
    store_prefs(v, FULL)
    store_prefs(v, {"farm_mode": "tracked", "strategy": "offense"})
    assert get_prefs(v) == {"farm_mode": "tracked", "strategy": "offense"}
    store_prefs(v, {})
    assert get_prefs(v) == {}


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("farm_mode", "on_demand"),
        ("farm_mode", "tracked"),
        ("strategy", "war_cwl"),
        ("composition", [LAB_TROOP, 9200008]),
        ("critical_path", True),
        ("critical_path", False),
        ("town_hall_skip_lanes", ["lab"]),
        ("town_hall_skip_lanes", []),
        ("composition_first", True),
    ],
)
def test_each_accepted_key_is_stored_alone(tmp_path: Path, key: str, value: Any) -> None:
    v = home_village(tmp_path)
    store_prefs(v, {key: value})
    assert get_prefs(v) == {key: value}


# (key, value, code): each value is refused by POST plans with that code.
REFUSED: list[tuple[str, Any, str]] = [
    ("farm_mode", "unlimited", "invalid_request"),
    ("farm_mode", "ON_DEMAND", "invalid_request"),
    ("farm_mode", None, "invalid_request"),
    ("farm_mode", 1, "invalid_request"),
    ("strategy", "no_such_strategy", "unknown_strategy"),
    ("strategy", 3, "invalid_request"),
    ("composition", [str(LAB_TROOP)], "invalid_request"),
    ("composition", LAB_TROOP, "invalid_request"),
    ("critical_path", "yes", "invalid_request"),
    ("critical_path", 1, "invalid_request"),
    ("town_hall_skip_lanes", "lab", "invalid_request"),
    ("town_hall_skip_lanes", [3], "invalid_request"),
    ("composition_first", "true", "invalid_request"),
    ("composition_first", None, "invalid_request"),
]


@pytest.mark.parametrize(("key", "value", "code"), REFUSED)
def test_put_refuses_what_post_plans_refuses_with_the_same_code(
    tmp_path: Path, key: str, value: Any, code: str
) -> None:
    v = home_village(tmp_path)
    plans_before = len(stored_params(v))
    in_plans = v.client.post(v.url("/plans"), json={**ENGINE, key: value})
    assert error_code(in_plans, 422) == code
    assert len(stored_params(v)) == plans_before

    store_prefs(v, {"critical_path": True})
    in_prefs = put_prefs(v, {key: value})
    assert error_code(in_prefs, 422) == code
    assert get_prefs(v) == {"critical_path": True}


def test_an_unknown_lane_gives_unknown_lane_as_in_post_plans(tmp_path: Path) -> None:
    v = home_village(tmp_path)
    in_plans = v.client.post(v.url("/plans"), json={**ENGINE, "town_hall_skip_lanes": ["moon"]})
    assert error_code(in_plans, 422) == "unknown_lane"

    in_prefs = put_prefs(v, {"town_hall_skip_lanes": ["moon"]})
    if in_prefs.status_code == 422:
        assert error_code(in_prefs, 422) == "unknown_lane"
        assert get_prefs(v) == {}
    else:
        assert ok(in_prefs) == {"town_hall_skip_lanes": ["moon"]}
        plans_before = len(stored_params(v))
        refused = v.client.post(v.url("/plans"), json=ENGINE)
        assert error_code(refused, 422) == "unknown_lane"
        assert len(stored_params(v)) == plans_before


@pytest.mark.parametrize(
    "doc",
    [
        {"bogus": 1},
        {"engine": "rollout"},
        {"profile": "repro"},
        {"horizon_days": 30},
        {"base": "builder"},
        {"goal": {"data_id": 9200001, "level": 2}},
        {"war_windows": []},
        {"strategy": "offense", "Strategy": "offense"},
    ],
    ids=["bogus", "engine", "profile", "horizon_days", "base", "goal", "war_windows", "case"],
)
def test_an_unknown_key_is_refused_with_invalid_request(
    tmp_path: Path, doc: dict[str, Any]
) -> None:
    v = home_village(tmp_path)
    store_prefs(v, {"critical_path": True})
    assert error_code(put_prefs(v, doc), 422) == "invalid_request"
    assert get_prefs(v) == {"critical_path": True}


@pytest.mark.parametrize("doc", [[], "on_demand", 1, None], ids=["list", "string", "int", "null"])
def test_a_document_that_is_not_an_object_is_refused_with_invalid_request(
    tmp_path: Path, doc: Any
) -> None:
    v = home_village(tmp_path)
    store_prefs(v, {"critical_path": True})
    assert error_code(put_prefs(v, doc), 422) == "invalid_request"
    assert get_prefs(v) == {"critical_path": True}


def test_the_preferences_of_one_base_do_not_affect_the_other(tmp_path: Path) -> None:
    v = both_bases_village(tmp_path)
    home = {"strategy": "defense", "critical_path": True}
    builder = {"strategy": "offense", "farm_mode": "on_demand", "composition": [GRUNT]}
    store_prefs(v, home, "home")
    assert get_prefs(v, "builder") == {}
    store_prefs(v, builder, "builder")
    assert get_prefs(v, "home") == home
    assert get_prefs(v) == home
    assert get_prefs(v, "builder") == builder

    store_prefs(v, {})  # no base: home
    assert get_prefs(v, "home") == {}
    assert get_prefs(v, "builder") == builder
    store_prefs(v, {"composition_first": True}, "home")
    store_prefs(v, {}, "builder")
    assert get_prefs(v, "builder") == {}
    assert get_prefs(v, "home") == {"composition_first": True}


def test_a_put_from_another_site_is_refused_and_changes_nothing(tmp_path: Path) -> None:
    v = home_village(tmp_path)
    store_prefs(v, {"critical_path": True})
    foreign = v.client.put(
        v.url("/preferences"),
        json={"farm_mode": "on_demand"},
        headers={"origin": "https://elsewhere.example"},
    )
    assert error_code(foreign, 403) == "forbidden_origin"
    assert get_prefs(v) == {"critical_path": True}

    own = v.client.put(
        v.url("/preferences"),
        json={"farm_mode": "on_demand"},
        headers={"origin": "http://testserver"},
    )
    assert ok(own) == {"farm_mode": "on_demand"}
    assert get_prefs(v) == {"farm_mode": "on_demand"}


def test_the_route_is_in_the_openapi_document(tmp_path: Path) -> None:
    v = home_village(tmp_path)
    paths = ok(v.client.get("/openapi.json"))["paths"]
    route = paths["/api/villages/{village_id}/preferences"]
    for method in ("get", "put"):
        names = {p["name"] for p in route[method].get("parameters", []) if p["in"] == "query"}
        assert "base" in names, method
    assert "requestBody" in route["put"]


# --------------------------------------------------------------------------- criterion 3: merge


def test_post_plans_fills_every_absent_key_from_the_preferences(tmp_path: Path) -> None:
    v = home_village(tmp_path)
    store_prefs(v, FULL)
    merged = post_plan(v, ENGINE)
    assert echoed(merged) == FULL
    latest = ok(v.client.get(v.url("/plans/latest")))
    assert latest["plan_id"] == merged["plan_id"]
    assert echoed(latest) == FULL

    # The stored params are the resolved values: the plan is the one of the explicit request.
    store_prefs(v, {})
    explicit = post_plan(v, {**ENGINE, **FULL})
    assert without_id(merged) == without_id(explicit)
    params = stored_params(v)
    assert params[merged["plan_id"]] == params[explicit["plan_id"]]
    for key, value in FULL.items():
        assert params[merged["plan_id"]][key] == value, key


def test_a_key_present_in_the_body_wins_even_at_its_default_value(tmp_path: Path) -> None:
    v = home_village(tmp_path)
    store_prefs(v, FULL)
    plan = post_plan(v, {**ENGINE, **DEFAULTS})
    assert echoed(plan) == DEFAULTS
    assert rows(plan) == TODAY_SMALL
    params = stored_params(v)[plan["plan_id"]]
    for key, value in DEFAULTS.items():
        assert params[key] == value, key


def test_the_body_wins_key_by_key_and_the_rest_comes_from_the_preferences(
    tmp_path: Path,
) -> None:
    v = home_village(tmp_path)
    store_prefs(v, FULL)
    body = {"strategy": "offense", "critical_path": False, "composition": []}
    merged = post_plan(v, {**ENGINE, **body})
    expected = {**FULL, **body}
    assert echoed(merged) == expected

    store_prefs(v, {})
    explicit = post_plan(v, {**ENGINE, **expected})
    assert without_id(merged) == without_id(explicit)
    params = stored_params(v)
    assert params[merged["plan_id"]] == params[explicit["plan_id"]]


def test_a_plan_reads_the_preferences_of_its_own_base(tmp_path: Path) -> None:
    v = both_bases_village(tmp_path)
    home = {"strategy": "defense", "critical_path": True}
    builder = {"strategy": "offense", "farm_mode": "on_demand"}
    store_prefs(v, home, "home")
    store_prefs(v, builder, "builder")

    home_plan = post_plan(v, ENGINE)
    builder_plan = post_plan(v, {**ENGINE, "base": "builder"})
    assert echoed(home_plan) == {**DEFAULTS, **home}
    assert echoed(builder_plan) == {**DEFAULTS, **builder}

    store_prefs(v, {}, "home")
    store_prefs(v, {}, "builder")
    explicit_home = post_plan(v, {**ENGINE, **home})
    explicit_builder = post_plan(v, {**ENGINE, "base": "builder", **builder})
    assert without_id(home_plan) == without_id(explicit_home)
    assert without_id(builder_plan) == without_id(explicit_builder)
    params = stored_params(v)
    assert params[home_plan["plan_id"]] == params[explicit_home["plan_id"]]
    assert params[builder_plan["plan_id"]] == params[explicit_builder["plan_id"]]
    assert params[builder_plan["plan_id"]]["base"] == "builder"


# --------------------------------------------------------------------------- criterion 4: farm_mode


def test_an_empty_body_plans_on_demand_from_the_stored_preference(tmp_path: Path) -> None:
    # No manual input at all: only an on-demand plan can be computed.
    v = home_village(tmp_path, manual=None, planner_overrides={"solver_max_time_s": 2.0})
    refused = v.client.post(v.url("/plans"), json={})
    assert error_code(refused, 409) == "missing_input"

    store_prefs(v, {"farm_mode": "on_demand"})
    plan = post_plan(v, {})
    assert plan["farm_mode"] == "on_demand"
    assert plan["assignments"]
    assert stored_params(v)[plan["plan_id"]]["farm_mode"] == "on_demand"

    tracked = v.client.post(v.url("/plans"), json={"farm_mode": "tracked"})
    assert error_code(tracked, 409) == "missing_input"


def test_farm_mode_tracked_in_the_body_beats_the_on_demand_preference(tmp_path: Path) -> None:
    v = home_village(tmp_path)
    store_prefs(v, {"farm_mode": "on_demand"})
    on_demand = post_plan(v, ENGINE)
    assert on_demand["farm_mode"] == "on_demand"
    assert rows(on_demand) != TODAY_SMALL  # the on-demand plan starts more than today's three

    tracked = post_plan(v, {**ENGINE, "farm_mode": "tracked"})
    assert tracked["farm_mode"] == "tracked"
    assert rows(tracked) == TODAY_SMALL
    params = stored_params(v)
    assert params[on_demand["plan_id"]]["farm_mode"] == "on_demand"
    assert params[tracked["plan_id"]]["farm_mode"] == "tracked"


# --------------------------------------------------------------------------- criterion 5: unchanged


def test_without_preferences_post_plans_answers_as_today(tmp_path: Path) -> None:
    v = both_bases_village(tmp_path)
    today = post_plan(v, ENGINE)
    assert echoed(today) == DEFAULTS
    assert get_prefs(v) == {}

    # Preferences of the builder base only, then an emptied home document: home is unchanged.
    store_prefs(v, FULL | {"composition": [GRUNT], "town_hall_skip_lanes": []}, "builder")
    with_builder_prefs = post_plan(v, ENGINE)
    store_prefs(v, {}, "home")
    emptied = post_plan(v, ENGINE)
    assert without_id(with_builder_prefs) == without_id(today)
    assert without_id(emptied) == without_id(today)
    params = stored_params(v)
    assert params[with_builder_prefs["plan_id"]] == params[today["plan_id"]]
    assert params[emptied["plan_id"]] == params[today["plan_id"]]


def test_without_preferences_the_home_plan_is_today_s(tmp_path: Path) -> None:
    v = home_village(tmp_path)
    plan = post_plan(v, ENGINE)
    assert rows(plan) == TODAY_SMALL
    assert echoed(plan) == DEFAULTS
    store_prefs(v, {})
    again = post_plan(v, ENGINE)
    assert without_id(again) == without_id(plan)


# --------------------------------------------------------------------------- criterion 6: storage


def new_migrations() -> list[Path]:
    return sorted(
        path for path in MIGRATIONS_DIR.glob("*.sql") if path.name not in MIGRATIONS_BEFORE_E35
    )


def pk_columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in connection.execute(f'PRAGMA table_info("{table}")') if row[5] > 0}


def test_the_preferences_live_in_a_new_table_keyed_by_village_and_base(tmp_path: Path) -> None:
    created = new_migrations()
    assert created, "no migration after 0010_plan_base.sql"
    for path in created:
        number = re.match(r"^(\d{4})_[a-z0-9_]+\.sql$", path.name)
        assert number is not None, path.name
        assert int(number.group(1)) > 10, path.name
        text = path.read_text(encoding="utf-8").upper()
        assert not re.search(r"\bBEGIN\b|\bCOMMIT\b", text), path.name

    v = both_bases_village(tmp_path)
    store_prefs(v, {"strategy": "defense"}, "home")
    store_prefs(v, {"strategy": "offense"}, "builder")
    with sqlite3.connect(v.data_dir / "clashpilot.db") as connection:
        applied = {row[0] for row in connection.execute("SELECT name FROM schema_migrations")}
        assert {path.name for path in created} <= applied
        tables = [
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        ]
        keyed = [t for t in tables if pk_columns(connection, t) == {"village_id", "base"}]
        assert len(keyed) == 1, keyed
        table = keyed[0]
        assert any(table in path.read_text(encoding="utf-8") for path in created), table
        stored = connection.execute(
            f'SELECT base FROM "{table}" WHERE village_id = ? ORDER BY base', (BB_VILLAGE,)
        ).fetchall()
    assert [row[0] for row in stored] == ["builder", "home"]


def test_the_preferences_survive_a_restart(tmp_path: Path) -> None:
    v = home_village(tmp_path, manual=None)
    store_prefs(v, {"farm_mode": "on_demand", "critical_path": True})
    store_prefs(v, {"strategy": "offense"}, "builder")
    v.client.close()

    again = restarted(v)
    assert get_prefs(again) == {"farm_mode": "on_demand", "critical_path": True}
    assert get_prefs(again, "builder") == {"strategy": "offense"}
    plan = post_plan(again, ENGINE)
    assert plan["farm_mode"] == "on_demand"
    assert plan["critical_path"] is True
