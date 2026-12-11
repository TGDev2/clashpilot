"""Acceptance tests for T05: the resource forecast and the recommended walls are gone. Frozen with
the task.

Guarantees:

- `GET /api/villages/{id}/forecast` and `GET /api/villages/{id}/farm-rate` answer 404, and
  `/openapi.json` holds neither path nor the schemas `ForecastOut` and `FarmRateOut`.
- The modules `clashpilot.planning.forecast`, `clashpilot.api.routers.forecast` and
  `clashpilot.storage.history` can no longer be imported, and `PUT .../manual` answers 200 without
  writing to `manual_history`.
- `clashpilot.planning.simulate` no longer exposes `Purchase`, and `simulate` refuses the argument
  `purchases` (TypeError).
- A wall level of a pack without duration is left out of the problem with the reason
  `instant_upgrade`; the reason `wall_sink` is never produced again (neither in the `excluded` list
  of a plan nor in the code).

Readings fixed here:

- The 404 of the two routes is asked for a village that has a stored plan, so that it cannot come
  from a missing plan (`no_plan`) or a missing village: the route itself is gone.
- "without writing to `manual_history`": the table holds no row of the village after the PUT; a
  later migration drops the table, and an absent table holds no row either.
- "never in the code": no file of `backend/src`, `backend/planbench` or `frontend/src` spells the
  reason, whatever its case (the SQL migrations, history of the database, are not code read here).
- These tests send no resource key (SPEC 6): the fictional pack below costs nothing, so the plan
  needs neither stock nor income, and the manual input only types the number of builders. They pin
  no plan: the engine `rollout` only has to give a plan, whatever its assignments.
"""

from __future__ import annotations

import importlib
import importlib.util
import inspect
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import clashpilot.planning  # noqa: F401  (registers the engines)
from clashpilot.api.app import create_app
from clashpilot.settings import Settings

HOUR = 3600
NOW = 1_795_766_400  # 2026-11-27T08:00:00Z
EXPORTED_AT = NOW - HOUR
VILLAGE = "FICTIFMUR"

ROOT = Path(__file__).resolve().parents[3]
CODE_FOLDERS = (
    ROOT / "backend" / "src",
    ROOT / "backend" / "planbench",
    ROOT / "frontend" / "src",
)
CODE_SUFFIXES = {".py", ".ts", ".tsx", ".mjs", ".js", ".json"}

TOWN_HALL = 9600001
HUT = 9600002
WALL = 9600003

FORECAST_PATH = "/api/villages/{village_id}/forecast"
FARM_RATE_PATH = "/api/villages/{village_id}/farm-rate"
REMOVED_MODULES = (
    "clashpilot.planning.forecast",
    "clashpilot.api.routers.forecast",
    "clashpilot.storage.history",
)
ENGINE = {"engine": "rollout", "profile": "repro"}


# --------------------------------------------------------------------------- fixture documents


def pack_doc() -> dict[str, Any]:
    """A fictional home village: a town hall, builder huts and walls whose levels take no time."""
    return {
        "schema_version": 1,
        "pack_id": "fictional-test-pack-walls",
        "game_version": "test-walls-0",
        "as_of": "2026-01-01",
        "fictional": True,
        "sources": [
            {
                "id": "s1",
                "label": "Source fictive de test",
                "url": "https://example.invalid/fictional-walls-pack",
                "retrieved_at": "2026-01-01",
                "license": "CC0-1.0",
            }
        ],
        "items": [
            {
                "data_id": TOWN_HALL,
                "name": "Beffroi des remparts",
                "kind": "building",
                "village": "home",
                "lane": "builder",
                "category": "town_hall",
                "tags": ["town_hall"],
                "max_count_by_th": {"1": 1, "2": 1},
            },
            {
                "data_id": HUT,
                "name": "Cabane des remparts",
                "kind": "building",
                "village": "home",
                "lane": "none",
                "category": "builder_hut",
                "tags": ["builder_hut"],
                "max_count_by_th": {"1": 2, "2": 2},
            },
            {
                "data_id": WALL,
                "name": "Rempart imaginaire",
                "kind": "wall",
                "village": "home",
                "lane": "builder",
                "category": "wall",
                "tags": ["instant_upgrade"],
                "max_count_by_th": {"1": 2, "2": 2},
            },
        ],
        "levels": [
            {"data_id": TOWN_HALL, "level": 1, "duration_s": 60, "cost": {}, "source": "s1"},
            {"data_id": TOWN_HALL, "level": 2, "duration_s": 7200, "cost": {}, "source": "s1"},
            {"data_id": HUT, "level": 1, "duration_s": 60, "cost": {}, "source": "s1"},
            {"data_id": WALL, "level": 1, "duration_s": 0, "cost": {}, "source": "s1"},
            {"data_id": WALL, "level": 2, "duration_s": 0, "cost": {}, "source": "s1"},
            {"data_id": WALL, "level": 3, "duration_s": 0, "cost": {}, "source": "s1"},
        ],
        "storage": [],
        "rules": {},
    }


def export_doc() -> dict[str, Any]:
    return {
        "tag": f"#{VILLAGE}",
        "timestamp": EXPORTED_AT,
        "buildings": [
            {"data": TOWN_HALL, "lvl": 1},
            {"data": HUT, "lvl": 1, "cnt": 2},
            {"data": WALL, "lvl": 1, "cnt": 2},
        ],
    }


PROFILE = {
    "tz": "UTC",
    "weekly": [],
    "exceptions": [],
    "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
}
MANUAL = {"builders_total": 2}


# --------------------------------------------------------------------------- HTTP fixture


def ok(response: Any, *codes: int) -> Any:
    assert response.status_code in (codes or (200,)), response.text
    return response.json()


def client_of(data_dir: Path) -> TestClient:
    settings = Settings(data_dir=data_dir, frontend_dist=data_dir / "no-dist")
    return TestClient(create_app(settings, clock=lambda: NOW))


def village(data_dir: Path) -> TestClient:
    """The fixture village with its pack, export, schedule and builder count: no plan yet."""
    client = client_of(data_dir)
    pack = pack_doc()
    ok(client.post("/api/gamedata/packs", json=pack), 200, 201)
    ok(client.put(f"/api/gamedata/packs/{pack['pack_id']}/active"))
    ok(
        client.post(
            "/api/villages/import",
            content=json.dumps(export_doc()).encode("utf-8"),
            headers={"content-type": "application/json"},
        ),
        200,
        201,
    )
    ok(client.put(f"/api/villages/{VILLAGE}/schedule", json=PROFILE))
    ok(client.put(f"/api/villages/{VILLAGE}/manual", json=MANUAL))
    return client


def post_plan(client: TestClient) -> dict[str, Any]:
    plan: dict[str, Any] = ok(client.post(f"/api/villages/{VILLAGE}/plans", json=ENGINE), 201)
    return plan


def history_rows(data_dir: Path) -> int:
    """Rows of the village in `manual_history`; 0 once the table is dropped."""
    with closing(sqlite3.connect(data_dir / "clashpilot.db")) as connection:
        tables = {
            name
            for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if "manual_history" not in tables:
            return 0
        (count,) = connection.execute(
            "SELECT COUNT(*) FROM manual_history WHERE village_id = ?", (VILLAGE,)
        ).fetchone()
    return int(count)


# --------------------------------------------------------------------------- routes and OpenAPI


@pytest.mark.parametrize("route", ["forecast", "farm-rate"])
def test_the_forecast_and_farm_rate_routes_answer_404_for_a_village_with_a_plan(
    tmp_path: Path, route: str
) -> None:
    client = village(tmp_path)
    post_plan(client)
    ok(client.get(f"/api/villages/{VILLAGE}/plans/latest"))

    response = client.get(f"/api/villages/{VILLAGE}/{route}")

    assert response.status_code == 404, f"GET .../{route} still answers: {response.text}"


def test_openapi_lists_neither_the_forecast_routes_nor_their_schemas(tmp_path: Path) -> None:
    document = ok(client_of(tmp_path).get("/openapi.json"))
    paths = set(document["paths"])
    schemas = set(document.get("components", {}).get("schemas", {}))

    assert "/api/villages/{village_id}/plans" in paths  # the document lists the routes
    assert FORECAST_PATH not in paths
    assert FARM_RATE_PATH not in paths
    assert "ForecastOut" not in schemas
    assert "FarmRateOut" not in schemas


# --------------------------------------------------------------------------- removed modules


@pytest.mark.parametrize("name", REMOVED_MODULES)
def test_the_forecast_modules_can_no_longer_be_imported(name: str) -> None:
    assert importlib.util.find_spec(name) is None, f"{name} still exists"
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(name)


def test_putting_the_manual_input_answers_200_and_writes_no_history(tmp_path: Path) -> None:
    client = village(tmp_path)

    answer = client.put(f"/api/villages/{VILLAGE}/manual", json={"builders_total": 3})

    assert answer.status_code == 200, answer.text
    assert history_rows(tmp_path) == 0
    ok(client.get(f"/api/villages/{VILLAGE}/manual"))


# --------------------------------------------------------------------------- simulate


def test_simulate_no_longer_exposes_purchase() -> None:
    module = importlib.import_module("clashpilot.planning.simulate")

    assert hasattr(module, "simulate")  # the module itself stays
    assert not hasattr(module, "Purchase"), "clashpilot.planning.simulate still exposes Purchase"


def test_simulate_refuses_the_purchases_argument() -> None:
    from clashpilot.planning.simulate import simulate

    assert "purchases" not in inspect.signature(simulate).parameters, (
        "simulate still takes a `purchases` argument"
    )
    # The call is refused when its arguments are bound, before the problem or the plan is read.
    with pytest.raises(TypeError, match="purchases"):
        simulate(object(), object(), purchases=())  # type: ignore[arg-type, call-arg]


# --------------------------------------------------------------------------- walls


def test_a_wall_level_without_duration_is_excluded_as_an_instant_upgrade(tmp_path: Path) -> None:
    client = village(tmp_path)

    plan = post_plan(client)

    walls = [entry for entry in plan["excluded"] if entry["data_id"] == WALL]
    assert walls, f"no wall level in excluded: {plan['excluded']}"
    assert {entry["reason"] for entry in walls} == {"instant_upgrade"}
    assert all(entry["reason"] != "wall_sink" for entry in plan["excluded"])
    assert all(a["data_id"] != WALL for a in plan["assignments"])
    latest = ok(client.get(f"/api/villages/{VILLAGE}/plans/latest"))
    assert "wall_sink" not in json.dumps(latest)


def test_no_code_spells_the_wall_sink_reason() -> None:
    files = [
        path
        for folder in CODE_FOLDERS
        for path in folder.rglob("*")
        if path.is_file()
        and path.suffix in CODE_SUFFIXES
        and "__pycache__" not in path.parts
        and "node_modules" not in path.parts
    ]
    assert any(path.name == "compile.py" for path in files)  # the sweep reads the compiler
    spelled = sorted(
        str(path.relative_to(ROOT))
        for path in files
        if "wall_sink" in path.read_text(encoding="utf-8", errors="replace").lower()
    )

    assert spelled == []
