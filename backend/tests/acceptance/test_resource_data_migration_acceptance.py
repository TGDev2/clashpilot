"""Acceptance tests for T10: migration 0012 of an existing database, after a backup copy.

SPEC (time-only planner) 4.3, 4.4, ADR-T1, ADR-T5 and annex A. Frozen with the task.

Shapes that the task text leaves open are fixed here:

- The database "au schéma 0011" is built in a temporary folder from the repository files whose
  name sorts before `0012` (0001 to 0011), applied with the `schema_migrations` table `migrate`
  creates. Its rows come from the application itself (pack, export, manual input, schedule, two
  home plans and a builder base plan, journal events, a scenario), computed in another folder,
  then copied and given the stored shapes of annex A: stocks, farm rates, storage override and
  gold pass in `village_manual`, `cost_pct` in the events, `farm_mode` in the preferences and the
  plan params and bodies, `costs` in the bodies, the `no_farm_rate` warning, the reliability
  factors `estimated_resource`, `stale_resource`, `aging_resource`, `cost` in the `task_started`
  payloads, the `spill` weight in the `priority_changed` payloads, `resources_corrected` rows,
  rune `item_used` rows (`payload.effect == "rune"`), `figures.remaining_cost` in the scenarios,
  `manual_history` rows and a `pack_overrides.cost`. A second village holds a manual document
  without any resource key and an empty event list.
- The migration is the repository file whose name starts with `0012_`; the copy is the single
  file `<data_dir>/clashpilot.before-0012_*.db`.
- "Inchangé" compares parsed JSON values; the journal rows kept are compared column by column
  (entry id included) in `entry_id` order. A kept `task_started` payload is its old payload
  without `cost`, a kept `priority_changed` payload its old one without the weight `spill`.
- A failed migration is produced by the repository 0012 file followed by a statement that fails
  (an insert into a table that does not exist), in a migrations folder holding 0001 to 0011 and
  that file, under the same name. "Garde son contenu d'avant" is the SQL dump of the database.
- "L'application démarre" is judged on the migrated database with `create_app` and its clock one
  hour after the plans; `POST plans` sends the engine `rollout`, profile `repro`.

Fictional data only (ADR-2): the pack `fixtures/packs/fictional_pack_builder_base.json` and the
export `fixtures/exports/fictional_export_builder_base.json` of E30.
"""

from __future__ import annotations

import copy
import json
import shutil
import sqlite3
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import clashpilot.planning  # noqa: F401  (registers the engines)
from clashpilot.api.app import create_app
from clashpilot.settings import Settings
from clashpilot.storage.db import DB_FILENAME, MIGRATIONS_DIR, open_db

HOUR = 3600
DAY = 24 * HOUR

BACKEND = Path(__file__).resolve().parents[2]
FIXTURES = BACKEND / "tests" / "fixtures"
PACK = FIXTURES / "packs" / "fictional_pack_builder_base.json"
EXPORT = FIXTURES / "exports" / "fictional_export_builder_base.json"

NOW = 1_795_852_800  # 2026-11-28T08:00:00Z, one hour after the export
VILLAGE = "FICTIFOUVR"
OTHER_VILLAGE = "FICTIFDEUX"
BASES = ("home", "builder")
ENGINE = {"engine": "rollout", "profile": "repro"}
OVERRIDES = {"max_rollouts": 200, "solver_window_days": 3, "solver_max_deterministic_time": 3.0}
COPY_PATTERN = "clashpilot.before-0012_*.db"
HOME_CANNON = 9300004

PROFILE = {
    "tz": "UTC",
    "weekly": [],
    "exceptions": [],
    "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
}

EVENTS = [
    {
        "label": "Semaine des ouvriers",
        "start": NOW,
        "end": NOW + 3 * DAY,
        "lane": "builder",
        "duration_pct": 80,
        "base": "home",
    },
    {
        "label": "Bonus du labo des étoiles",
        "start": NOW + DAY,
        "end": NOW + 2 * DAY,
        "lane": "lab",
        "duration_pct": 90,
        "base": "builder",
    },
    {
        "label": "Fête du village",
        "start": NOW + 4 * DAY,
        "end": NOW + 5 * DAY,
        "lane": "builder",
        "duration_pct": 100,
        "base": "home",
    },
]
MANUAL = {
    "builders_total": 2,
    "builder_base_builders": 3,
    "magic_items": {"book_of_building": 1, "builder_potion": 2},
    "events": EVENTS,
}
# The keys of annex A the migration removes from `village_manual.body_json`.
OLD_MANUAL_KEYS = {
    "resources": {
        "gold": {"value": 120_000, "status": "confirmed", "as_of": NOW - HOUR},
        "elixir": {"value": 80_000, "status": "estimated", "as_of": NOW - 9 * DAY},
    },
    "farm_rate": {"gold": {"low": 1000, "expected": 2000, "high": 3000}},
    "storage_override": {"gold": 500_000},
    "gold_pass": {},
}
EVENT_COST_PCTS = [50, 70, None]  # None: an event stored without `cost_pct`
OTHER_MANUAL = {"builders_total": 4, "events": []}  # no resource key, no event

PREFERENCES = {
    (VILLAGE, "home"): {"critical_path": True, "farm_mode": "on_demand"},
    (VILLAGE, "builder"): {"critical_path": True},
    (OTHER_VILLAGE, "home"): {"farm_mode": "tracked"},
    (OTHER_VILLAGE, "builder"): {},
}

RELIABILITY_FACTORS = [
    {"code": "estimated_resource", "message": "La ressource Or est estimée.", "value": "gold"},
    {
        "code": "stale_resource",
        "message": "La ressource Or date de plus de 7 jours.",
        "value": "gold",
    },
    {"code": "aging_resource", "message": "La ressource Élixir a 7 jours.", "value": "elixir"},
]
RESOURCE_FACTORS = {"estimated_resource", "stale_resource", "aging_resource"}

PACK_OVERRIDE_COST = json.dumps({"gold": 4321})

TABLES_COPIED = (
    "gamedata_packs",
    "villages",
    "village_snapshots",
    "village_api_levels",
    "schedule_profile",
    "plans",
    "journal",
    "scenarios",
)
DOCUMENT_TABLES = (
    "manual_history",
    "village_manual",
    "village_preferences",
    "plans",
    "journal",
    "scenarios",
    "pack_overrides",
)


# --------------------------------------------------------------------------- helpers


def ok(response: Any, *codes: int) -> Any:
    assert response.status_code in (codes or (200,)), response.text
    return response.json()


def url(path: str) -> str:
    return f"/api/villages/{VILLAGE}{path}"


def migration_0012() -> Path:
    files = sorted(MIGRATIONS_DIR.glob("0012_*.sql"))
    assert len(files) == 1, f"migration 0012 is missing from {MIGRATIONS_DIR}: {files}"
    return files[0]


def files_before_0012() -> list[Path]:
    files = [p for p in sorted(MIGRATIONS_DIR.glob("*.sql")) if p.name < "0012"]
    assert [p.name[:4] for p in files] == [f"{n:04d}" for n in range(1, 12)], files
    return files


def backup_copies(data_dir: Path) -> list[Path]:
    return sorted(data_dir.glob(COPY_PATTERN))


def the_copy(data_dir: Path) -> Path:
    copies = backup_copies(data_dir)
    assert len(copies) == 1, (
        f"no single backup copy {COPY_PATTERN} in {data_dir}: {[p.name for p in copies]}"
    )
    return copies[0]


def connect_file(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def table_exists(connection: sqlite3.Connection, name: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone()
    return row is not None


def columns(connection: sqlite3.Connection, table: str) -> list[str]:
    return [row["name"] for row in connection.execute(f"PRAGMA table_info({table})")]


def rows(connection: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    if not table_exists(connection, table):
        return []
    return [dict(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY rowid")]


def documents(path: Path) -> dict[str, list[dict[str, Any]]]:
    connection = connect_file(path)
    try:
        return {table: rows(connection, table) for table in DOCUMENT_TABLES}
    finally:
        connection.close()


def migration_names(path: Path) -> list[str]:
    connection = connect_file(path)
    try:
        return sorted(row[0] for row in connection.execute("SELECT name FROM schema_migrations"))
    finally:
        connection.close()


def dump(path: Path) -> list[str]:
    connection = sqlite3.connect(path)
    try:
        return list(connection.iterdump())
    finally:
        connection.close()


def without(document: Mapping[str, Any], *keys: str) -> dict[str, Any]:
    return {key: value for key, value in document.items() if key not in keys}


def keys_anywhere(value: Any) -> set[str]:
    """Every mapping key at any depth of a JSON value."""
    if isinstance(value, dict):
        found = set(value)
        for item in value.values():
            found |= keys_anywhere(item)
        return found
    if isinstance(value, list):
        found = set()
        for item in value:
            found |= keys_anywhere(item)
        return found
    return set()


def migrate_once(data_dir: Path) -> None:
    with open_db(data_dir):
        pass


# --------------------------------------------------------------------------- database at 0011


class Clock:
    def __init__(self, now: int) -> None:
        self.now = now

    def __call__(self) -> int:
        return self.now


def settings(data_dir: Path) -> Settings:
    return Settings(
        data_dir=data_dir, frontend_dist=data_dir / "no-dist", planner_overrides=OVERRIDES
    )


def first_start(plan: Mapping[str, Any]) -> str:
    planned = [a for a in plan["assignments"] if a["status"] == "planned" and a["start"] == NOW]
    assert planned, plan["assignments"]
    task_id: str = planned[0]["task_id"]
    return task_id


def application_rows(source: Path) -> None:
    """Pack, export, manual input, schedule, plans of both bases, events and a scenario, computed
    by the application of today in `source`."""
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    with TestClient(create_app(settings(source), clock=Clock(NOW))) as client:
        ok(client.post("/api/gamedata/packs", json=pack), 200, 201)
        ok(client.put(f"/api/gamedata/packs/{pack['pack_id']}/active"))
        ok(
            client.post(
                "/api/villages/import",
                content=EXPORT.read_bytes(),
                headers={"content-type": "application/json"},
            ),
            200,
            201,
        )
        ok(client.put(url("/schedule"), json=PROFILE))
        ok(client.put(url("/manual"), json=MANUAL))
        home = ok(client.post(url("/plans"), json=ENGINE), 201)
        builder = ok(client.post(url("/plans"), json={**ENGINE, "base": "builder"}), 201)
        events = url(f"/plans/{home['plan_id']}/events")
        started = ok(
            client.post(events, json={"type": "task_started", "task_id": first_start(home)})
        )
        changed = ok(
            client.post(
                url(f"/plans/{started['plan_id']}/events"),
                json={"type": "priority_changed", "objective": {"idle": 0.3}},
            )
        )
        ok(
            client.post(
                url(f"/plans/{changed['plan_id']}/events"),
                json={"type": "game_data_updated", "pack_id": pack["pack_id"]},
            )
        )
        ok(
            client.post(
                url(f"/plans/{builder['plan_id']}/events"),
                params={"base": "builder"},
                json={"type": "priority_changed", "objective": {"night": 0.1}},
            )
        )
        ok(
            client.post(
                url("/scenarios"),
                json={
                    "name": "Une connexion",
                    "overlays": [{"type": "reduce_play", "max_logins_per_day": 1}],
                    **ENGINE,
                },
            ),
            201,
        )
        # Positive witness of the routes the migrated database is judged on.
        for base in BASES:
            for path in ("/preferences", "/plans/latest", "/recommendations/now", "/journal"):
                ok(client.get(url(path), params={"base": base}))
        for path in ("/state", "/manual", "/scenarios"):
            ok(client.get(url(path)))


def old_manual() -> dict[str, Any]:
    events = []
    for event, cost_pct in zip(EVENTS, EVENT_COST_PCTS, strict=True):
        stored = dict(event)
        if cost_pct is not None:
            stored["cost_pct"] = cost_pct
        events.append(stored)
    return {**copy.deepcopy(OLD_MANUAL_KEYS), **copy.deepcopy(MANUAL), "events": events}


def old_plan(row: dict[str, Any], index: int) -> dict[str, Any]:
    on_demand = index % 2 == 0
    mode = "on_demand" if on_demand else "tracked"
    params = json.loads(row["params"])
    params["farm_mode"] = mode
    body = json.loads(row["body"])
    body["farm_mode"] = mode
    body["warnings"] = [*body["warnings"], "no_farm_rate"]
    if on_demand:
        body["costs"] = {
            a["task_id"]: {"gold": 1000 + i} for i, a in enumerate(body["assignments"])
        }
    reliability = json.loads(row["reliability"])
    reliability = {"level": "low", "factors": [*reliability["factors"], *RELIABILITY_FACTORS]}
    warnings = [*json.loads(row["warnings"]), "no_farm_rate"]
    return {
        **row,
        "params": json.dumps(params),
        "body": json.dumps(body),
        "reliability": json.dumps(reliability),
        "warnings": json.dumps(warnings),
    }


def old_journal(source_rows: list[dict[str, Any]], home_plan: int) -> list[dict[str, Any]]:
    """The journal rows of the application with the annex A keys, and rows of the removed types
    between them."""
    stored: list[dict[str, Any]] = []

    def add(row: dict[str, Any]) -> None:
        stored.append({**row, "entry_id": len(stored) + 1})

    def removed(kind: str, at: int, plan_id: int | None) -> None:
        payload: dict[str, Any]
        if kind == "resources_corrected":
            payload, task_id = {"resources": {"gold": 90_000, "elixir": 40_000}}, None
        else:
            payload = {
                "item": "rune_of_gold",
                "effect": "rune",
                "resource": "gold",
                "value": 500_000,
            }
            task_id = None
        add(
            {
                "village_id": VILLAGE,
                "type": kind,
                "at": at,
                "task_id": task_id,
                "payload": json.dumps(payload),
                "plan_id": plan_id,
                "created_at": at,
            }
        )

    removed("resources_corrected", NOW, home_plan)
    for row in source_rows:
        payload = json.loads(row["payload"])
        if row["type"] == "task_started":
            payload["cost"] = {"elixir": 0, "gold": 1500}
        if row["type"] == "priority_changed":
            payload["objective"] = {**payload["objective"], "spill": 0.3}
        add({**row, "payload": json.dumps(payload)})
        removed("item_used", row["at"], row["plan_id"])
    removed("resources_corrected", NOW + 60, None)
    return stored


def old_scenario(row: dict[str, Any]) -> dict[str, Any]:
    body = json.loads(row["body"])
    body["figures"] = {**(body.get("figures") or {}), "remaining_cost": {"gold": 250_000}}
    return {**row, "body": json.dumps(body)}


def insert(connection: sqlite3.Connection, table: str, row: Mapping[str, Any]) -> None:
    names = [name for name in columns(connection, table) if name in row]
    connection.execute(
        f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join('?' for _ in names)})",
        [row[name] for name in names],
    )


def build_database_0011(target: Path, source: Path) -> None:
    target.mkdir(parents=True)
    source_db = connect_file(source / DB_FILENAME)
    connection = connect_file(target / DB_FILENAME)
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "name TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        for path in files_before_0012():
            connection.executescript(path.read_text(encoding="utf-8"))
            connection.execute("INSERT INTO schema_migrations (name) VALUES (?)", (path.name,))
        connection.commit()

        source_rows = {table: rows(source_db, table) for table in TABLES_COPIED}
        plans = source_rows["plans"]
        assert {json.loads(p["params"]).get("base", "home") for p in plans} == set(BASES)
        home_plan = next(p["plan_id"] for p in plans if p["base"] == "home")
        for table in TABLES_COPIED:
            if table == "plans":
                table_rows = [old_plan(row, i) for i, row in enumerate(plans)]
            elif table == "journal":
                table_rows = old_journal(source_rows["journal"], home_plan)
            elif table == "scenarios":
                assert source_rows["scenarios"], "the application stored no scenario"
                table_rows = [old_scenario(row) for row in source_rows["scenarios"]]
            else:
                table_rows = source_rows[table]
            for row in table_rows:
                insert(connection, table, row)

        insert(connection, "villages", {"village_id": OTHER_VILLAGE, "created_at": NOW})
        for village, document in ((VILLAGE, old_manual()), (OTHER_VILLAGE, OTHER_MANUAL)):
            insert(
                connection,
                "village_manual",
                {"village_id": village, "body_json": json.dumps(document), "updated_at": NOW},
            )
        for (village, base), document in PREFERENCES.items():
            insert(
                connection,
                "village_preferences",
                {
                    "village_id": village,
                    "base": base,
                    "body_json": json.dumps(document),
                    "updated_at": NOW,
                },
            )
        for village, resource, value, as_of in (
            (VILLAGE, "gold", 100_000, NOW - 2 * DAY),
            (VILLAGE, "elixir", 50_000, NOW - 2 * DAY),
            (VILLAGE, "gold", 120_000, NOW - HOUR),
            (OTHER_VILLAGE, "dark_elixir", 3_000, NOW - DAY),
        ):
            insert(
                connection,
                "manual_history",
                {
                    "village_id": village,
                    "resource": resource,
                    "value": value,
                    "as_of": as_of,
                    "recorded_at": as_of,
                },
            )
        pack_id = source_rows["gamedata_packs"][0]["pack_id"]
        insert(
            connection,
            "pack_overrides",
            {
                "pack_id": pack_id,
                "data_id": HOME_CANNON,
                "level": 2,
                "duration_s": None,
                "cost": PACK_OVERRIDE_COST,
                "note": "correction",
                "updated_at": NOW,
            },
        )
        connection.commit()
        problems = list(connection.execute("PRAGMA foreign_key_check"))
        assert not problems, [tuple(p) for p in problems]
    finally:
        connection.close()
        source_db.close()


@pytest.fixture(scope="module")
def template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("schema_0011")
    application_rows(root / "source")
    build_database_0011(root / "template", root / "source")
    return root / "template" / DB_FILENAME


@pytest.fixture
def data_dir(template: Path, tmp_path: Path) -> Iterator[Path]:
    folder = tmp_path / "data"
    folder.mkdir()
    shutil.copyfile(template, folder / DB_FILENAME)
    yield folder


@pytest.fixture
def before(data_dir: Path) -> dict[str, list[dict[str, Any]]]:
    """The documents of the database at 0011, read before any `open_db`."""
    return documents(data_dir / DB_FILENAME)


@pytest.fixture
def migrated(
    data_dir: Path, before: dict[str, list[dict[str, Any]]]
) -> Iterator[sqlite3.Connection]:
    migrate_once(data_dir)
    connection = connect_file(data_dir / DB_FILENAME)
    try:
        assert not table_exists(connection, "manual_history"), "migration 0012 did not run"
        yield connection
    finally:
        connection.close()


def by_key(table_rows: list[dict[str, Any]], *keys: str) -> dict[tuple[Any, ...], dict[str, Any]]:
    return {tuple(row[key] for key in keys): row for row in table_rows}


# ================================================================ 1. the backup copy


def test_the_first_open_db_copies_the_0011_database_before_migrating(
    data_dir: Path, before: dict[str, list[dict[str, Any]]]
) -> None:
    assert len(before["manual_history"]) == 4
    assert not backup_copies(data_dir)

    migrate_once(data_dir)

    copy_path = the_copy(data_dir)
    assert copy_path.parent == data_dir
    assert copy_path.name == f"clashpilot.before-{migration_0012().stem}.db"
    connection = connect_file(copy_path)
    try:
        assert table_exists(connection, "manual_history")
        names = [row[0] for row in connection.execute("SELECT name FROM schema_migrations")]
    finally:
        connection.close()
    assert not [name for name in names if name.startswith("0012")], names
    assert sorted(names) == [p.name for p in files_before_0012()]
    assert documents(copy_path) == before


def test_a_second_open_db_keeps_the_copy_byte_for_byte(data_dir: Path) -> None:
    migrate_once(data_dir)
    copy_path = the_copy(data_dir)
    content = copy_path.read_bytes()

    migrate_once(data_dir)

    assert backup_copies(data_dir) == [copy_path]
    assert copy_path.read_bytes() == content


def test_a_new_database_gets_no_copy(tmp_path: Path) -> None:
    data_dir = tmp_path / "new"
    migrate_once(data_dir)

    assert migration_0012().name in migration_names(data_dir / DB_FILENAME)
    assert not list(data_dir.glob("clashpilot.before-*"))


# ================================================================ 2. the rewritten documents


def test_the_migration_drops_manual_history(migrated: sqlite3.Connection) -> None:
    assert not table_exists(migrated, "manual_history")
    migrated.close()


def test_the_manual_documents_lose_their_resource_keys_only(
    migrated: sqlite3.Connection, before: dict[str, list[dict[str, Any]]]
) -> None:
    after = by_key(rows(migrated, "village_manual"), "village_id")
    migrated.close()
    old = by_key(before["village_manual"], "village_id")
    assert after.keys() == old.keys() == {(VILLAGE,), (OTHER_VILLAGE,)}
    for key, row in old.items():
        previous = json.loads(row["body_json"])
        document = json.loads(after[key]["body_json"])
        for removed in ("resources", "farm_rate", "storage_override", "gold_pass"):
            assert removed not in document, (key, removed)
        for kept in ("builders_total", "builder_base_builders", "magic_items"):
            assert document.get(kept) == previous.get(kept), (key, kept)
            assert (kept in document) == (kept in previous), (key, kept)
        assert document["events"] == [without(e, "cost_pct") for e in previous["events"]]
    assert json.loads(after[(VILLAGE,)]["body_json"])["events"] == EVENTS
    assert json.loads(after[(OTHER_VILLAGE,)]["body_json"]) == OTHER_MANUAL


def test_preferences_and_plans_lose_the_farm_mode_and_the_resource_figures(
    migrated: sqlite3.Connection, before: dict[str, list[dict[str, Any]]]
) -> None:
    preferences = by_key(rows(migrated, "village_preferences"), "village_id", "base")
    plans = by_key(rows(migrated, "plans"), "plan_id")
    migrated.close()

    old_preferences = by_key(before["village_preferences"], "village_id", "base")
    assert preferences.keys() == old_preferences.keys()
    for key, row in old_preferences.items():
        expected = without(json.loads(row["body_json"]), "farm_mode")
        assert json.loads(preferences[key]["body_json"]) == expected, key

    old_plans = by_key(before["plans"], "plan_id")
    assert plans.keys() == old_plans.keys()
    assert len(plans) >= 4
    for key, row in old_plans.items():
        plan = plans[key]
        params = json.loads(plan["params"])
        body = json.loads(plan["body"])
        assert "farm_mode" not in params, key
        assert "farm_mode" not in body, key
        assert "costs" not in body, key
        assert "no_farm_rate" not in json.loads(plan["warnings"]), key
        assert "no_farm_rate" not in body["warnings"], key
        codes = {factor["code"] for factor in json.loads(plan["reliability"])["factors"]}
        assert not codes & RESOURCE_FACTORS, (key, codes)
        assert json.loads(plan["assignments"]) == json.loads(row["assignments"]), key
        assert body["assignments"] == json.loads(row["body"])["assignments"], key


def test_the_journal_loses_the_resource_rows_and_keys_and_keeps_the_others_in_order(
    migrated: sqlite3.Connection, before: dict[str, list[dict[str, Any]]]
) -> None:
    after = rows(migrated, "journal")
    migrated.close()
    old = before["journal"]
    assert {row["type"] for row in old} >= {
        "resources_corrected",
        "item_used",
        "task_started",
        "priority_changed",
        "game_data_updated",
    }

    def gone(row: Mapping[str, Any]) -> bool:
        if row["type"] == "resources_corrected":
            return True
        return bool(
            row["type"] == "item_used" and json.loads(row["payload"]).get("effect") == "rune"
        )

    expected = []
    for row in old:
        if gone(row):
            continue
        payload = json.loads(row["payload"])
        if row["type"] == "task_started":
            payload = without(payload, "cost")
        if row["type"] == "priority_changed":
            payload = {**payload, "objective": without(payload["objective"], "spill")}
        expected.append({**row, "payload": payload})

    assert not [row for row in after if row["type"] == "resources_corrected"]
    assert not [row for row in after if gone(row)]
    for row in after:
        payload = json.loads(row["payload"])
        if row["type"] == "task_started":
            assert "cost" not in payload, row
        if row["type"] == "priority_changed":
            assert "spill" not in payload["objective"], row
    assert [{**row, "payload": json.loads(row["payload"])} for row in after] == expected
    assert [row["entry_id"] for row in after] == sorted(row["entry_id"] for row in after)


def test_scenarios_lose_remaining_cost_and_pack_overrides_keep_their_cost(
    migrated: sqlite3.Connection, before: dict[str, list[dict[str, Any]]]
) -> None:
    scenarios = rows(migrated, "scenarios")
    overrides = rows(migrated, "pack_overrides")
    migrated.close()
    assert len(scenarios) == len(before["scenarios"]) >= 1
    for row in scenarios:
        assert "remaining_cost" not in keys_anywhere(json.loads(row["body"])), row["scenario_id"]
    assert overrides == before["pack_overrides"]
    assert [row["cost"] for row in overrides] == [PACK_OVERRIDE_COST]


# ================================================================ 3. the application starts


def test_the_application_starts_on_the_migrated_database(
    migrated: sqlite3.Connection, data_dir: Path
) -> None:
    migrated.close()
    app = create_app(settings(data_dir), clock=Clock(NOW + HOUR))
    with TestClient(app, raise_server_exceptions=False) as client:
        answers: dict[str, int] = {}
        for path in ("/state", "/manual", "/scenarios"):
            answers[path] = client.get(url(path)).status_code
        for base in BASES:
            for path in ("/preferences", "/plans/latest", "/recommendations/now", "/journal"):
                answers[f"{path}?base={base}"] = client.get(
                    url(path), params={"base": base}
                ).status_code
        answers["POST /plans"] = client.post(url("/plans"), json=ENGINE).status_code
    expected = {path: 200 for path in answers}
    expected["POST /plans"] = 201
    assert answers == expected


# ================================================================ 4. a failed migration


def test_a_failed_migration_is_rolled_back_and_the_copy_stays(
    data_dir: Path, tmp_path: Path
) -> None:
    real = migration_0012()
    failing = tmp_path / "failing_migrations"
    failing.mkdir()
    for path in files_before_0012():
        shutil.copyfile(path, failing / path.name)
    (failing / real.name).write_bytes(
        real.read_bytes() + b"\n;\nINSERT INTO t10_missing_table VALUES (1);\n"
    )
    database = data_dir / DB_FILENAME
    content = dump(database)
    assert any("manual_history" in line for line in content)

    with pytest.raises(sqlite3.Error), open_db(data_dir, failing):
        pass

    assert dump(database) == content
    copy_path = the_copy(data_dir)
    assert copy_path.name == f"clashpilot.before-{real.stem}.db"
    assert not [n for n in migration_names(copy_path) if n.startswith("0012")]
