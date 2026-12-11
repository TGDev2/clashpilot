from __future__ import annotations

import json
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from clashpilot.api.errors import ApiError, register_error_handlers
from clashpilot.storage.db import (
    MIGRATIONS_DIR,
    backup_before,
    connect,
    is_destructive,
    migrate,
    open_db,
)


def write(directory: Path, name: str, sql: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(sql, encoding="utf-8")


def tables(connection: sqlite3.Connection) -> set[str]:
    rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    return {row[0] for row in rows}


def test_connect_enables_wal_and_foreign_keys(tmp_path: Path) -> None:
    connection = connect(tmp_path / "nested" / "data")
    try:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        connection.close()


def test_migrate_applies_each_file_once(tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    write(migrations, "0001_a.sql", "CREATE TABLE a (id INTEGER);")
    connection = connect(tmp_path / "data")
    try:
        assert migrate(connection, migrations) == ["0001_a.sql"]
        assert migrate(connection, migrations) == []
        assert "a" in tables(connection)
    finally:
        connection.close()


def test_migrate_applies_a_lower_number_delivered_after_a_higher_one(tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    write(migrations, "0005_late.sql", "CREATE TABLE late (id INTEGER);")
    connection = connect(tmp_path / "data")
    try:
        migrate(connection, migrations)
        write(migrations, "0003_middle.sql", "CREATE TABLE middle (id INTEGER);")
        assert migrate(connection, migrations) == ["0003_middle.sql"]
        assert {"late", "middle"} <= tables(connection)
    finally:
        connection.close()


def test_failed_migration_is_rolled_back_and_not_recorded(tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    write(migrations, "0001_bad.sql", "CREATE TABLE half (id INTEGER);\nNOT VALID SQL;")
    connection = connect(tmp_path / "data")
    try:
        with pytest.raises(sqlite3.Error):
            migrate(connection, migrations)
        assert "half" not in tables(connection)
        assert connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 0
    finally:
        connection.close()


def test_open_db_rolls_back_on_error_and_commits_on_success(tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    write(migrations, "0001_t.sql", "CREATE TABLE t (id INTEGER);")
    with open_db(tmp_path / "data", migrations) as connection:
        connection.execute("INSERT INTO t VALUES (1)")
    with pytest.raises(RuntimeError), open_db(tmp_path / "data", migrations) as connection:
        connection.execute("INSERT INTO t VALUES (2)")
        raise RuntimeError("boom")
    with open_db(tmp_path / "data", migrations) as connection:
        assert [row[0] for row in connection.execute("SELECT id FROM t")] == [1]


def test_api_error_is_answered_in_the_contract_format() -> None:
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/boom")
    def boom() -> None:
        raise ApiError(418, "teapot", "Théière.", ["a", "b"])

    @app.get("/plain")
    def plain() -> None:
        raise ApiError(409, "plain", "Simple.")

    client = TestClient(app)
    response = client.get("/boom")
    assert response.status_code == 418
    assert response.json() == {
        "detail": {"code": "teapot", "message": "Théière.", "errors": ["a", "b"]}
    }
    assert client.get("/plain").json() == {"detail": {"code": "plain", "message": "Simple."}}


def test_malformed_request_body_follows_the_error_contract(tmp_path: Path) -> None:
    from clashpilot.api.app import create_app
    from clashpilot.settings import Settings

    client = TestClient(create_app(Settings(data_dir=tmp_path, frontend_dist=tmp_path / "none")))
    response = client.post("/api/gamedata/packs", json=[1, 2])
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "invalid_request"
    assert detail["errors"]


# --------------------------------------------------------------------------- backup (SPEC 4.4)


def backups(data_dir: Path) -> list[str]:
    return sorted(path.name for path in data_dir.glob("clashpilot.before-*"))


def test_a_destructive_file_is_detected_whatever_its_line_endings(tmp_path: Path) -> None:
    lf, crlf, other = tmp_path / "lf.sql", tmp_path / "crlf.sql", tmp_path / "other.sql"
    lf.write_bytes(b"-- destructive\nDROP TABLE a;\n")
    crlf.write_bytes(b"-- destructive\r\nDROP TABLE a;\r\n")
    other.write_bytes(b"-- not destructive\n-- destructive\nDROP TABLE a;\n")
    assert is_destructive(lf)
    assert is_destructive(crlf)
    assert not is_destructive(other)


def test_only_the_first_destructive_pending_file_gives_a_copy(tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    data_dir = tmp_path / "data"
    write(migrations, "0001_a.sql", "CREATE TABLE a (id INTEGER);")
    with open_db(data_dir, migrations):
        pass
    write(migrations, "0002_safe.sql", "CREATE TABLE b (id INTEGER);")
    write(migrations, "0003_drop.sql", "-- destructive\nDROP TABLE a;")
    write(migrations, "0004_drop.sql", "-- destructive\nDROP TABLE b;")
    with open_db(data_dir, migrations) as connection:
        assert {"a", "b"}.isdisjoint(tables(connection))
    assert backups(data_dir) == ["clashpilot.before-0003_drop.db"]
    copy = sqlite3.connect(data_dir / "clashpilot.before-0003_drop.db")
    try:
        assert "a" in tables(copy)
        assert "b" not in tables(copy)
    finally:
        copy.close()


def test_a_safe_pending_file_gives_no_copy(tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    data_dir = tmp_path / "data"
    write(migrations, "0001_a.sql", "CREATE TABLE a (id INTEGER);")
    with open_db(data_dir, migrations):
        pass
    write(migrations, "0002_b.sql", "CREATE TABLE b (id INTEGER);")
    with open_db(data_dir, migrations):
        pass
    assert backups(data_dir) == []


def test_an_existing_copy_is_never_overwritten(tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    data_dir = tmp_path / "data"
    write(migrations, "0001_a.sql", "CREATE TABLE a (id INTEGER);")
    with open_db(data_dir, migrations):
        pass
    (data_dir / "clashpilot.before-0002_drop.db").write_bytes(b"kept")
    write(migrations, "0002_drop.sql", "-- destructive\nDROP TABLE a;")
    with open_db(data_dir, migrations):
        pass
    assert (data_dir / "clashpilot.before-0002_drop.db").read_bytes() == b"kept"
    assert backups(data_dir) == ["clashpilot.before-0002_drop.db"]


def test_an_in_memory_database_gets_no_copy(tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    write(migrations, "0001_a.sql", "CREATE TABLE a (id INTEGER);")
    connection = sqlite3.connect(":memory:")
    try:
        migrate(connection, migrations)
        write(migrations, "0002_drop.sql", "-- destructive\nDROP TABLE a;")
        assert backup_before(connection, migrations / "0002_drop.sql") is None
        assert migrate(connection, migrations) == ["0002_drop.sql"]
    finally:
        connection.close()
    assert sorted(path.name for path in tmp_path.rglob("*.db")) == []


def test_concurrent_open_db_copy_and_migrate_once(tmp_path: Path) -> None:
    migrations = tmp_path / "migrations"
    data_dir = tmp_path / "data"
    write(migrations, "0001_a.sql", "CREATE TABLE a (id INTEGER);")
    with open_db(data_dir, migrations) as connection:
        connection.execute("INSERT INTO a VALUES (1)")
    write(migrations, "0002_drop.sql", "-- destructive\nDROP TABLE a;")

    def request() -> None:
        with open_db(data_dir, migrations):
            pass

    with ThreadPoolExecutor(max_workers=8) as pool:
        for future in [pool.submit(request) for _ in range(16)]:
            future.result()
    assert backups(data_dir) == ["clashpilot.before-0002_drop.db"]
    with open_db(data_dir, migrations) as connection:
        names = [row[0] for row in connection.execute("SELECT name FROM schema_migrations")]
    assert sorted(names) == ["0001_a.sql", "0002_drop.sql"]


# --------------------------------------------------------------------------- 0012 (SPEC annex A)


def database_at_0011(data_dir: Path) -> None:
    """A database migrated with the repository files before 0012."""
    before = data_dir.parent / "migrations_0011"
    before.mkdir()
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if path.name < "0012":
            (before / path.name).write_bytes(path.read_bytes())
    with open_db(data_dir, before):
        pass


def test_0012_leaves_documents_that_are_not_json_objects_alone(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    database_at_0011(data_dir)
    odd = ["null", "", "not json", "[]", "{}", '{"events": null}', '{"events": [1, "x", null]}']
    connection = connect(data_dir)
    try:
        for index, body in enumerate(odd):
            village = f"V{index}"
            connection.execute("INSERT INTO villages VALUES (?, 0)", (village,))
            connection.execute("INSERT INTO village_manual VALUES (?, ?, 0)", (village, body))
            connection.execute(
                "INSERT INTO village_preferences VALUES (?, 'home', ?, 0)", (village, body)
            )
            connection.execute(
                "INSERT INTO journal (village_id, type, at, payload, created_at) "
                "VALUES (?, 'item_used', 0, ?, 0)",
                (village, body),
            )
        connection.commit()
    finally:
        connection.close()

    with open_db(data_dir) as connection:
        manual = [row[0] for row in connection.execute("SELECT body_json FROM village_manual")]
        preferences = [
            row[0] for row in connection.execute("SELECT body_json FROM village_preferences")
        ]
        journal = [row[0] for row in connection.execute("SELECT payload FROM journal")]
    assert manual == odd
    assert preferences == odd
    assert journal == odd


def test_0012_recomputes_the_reliability_level_from_the_factors_left(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    database_at_0011(data_dir)
    fictional = {"code": "fictional_pack", "message": "m", "value": True}
    stale = {"code": "stale_resource", "message": "m", "value": "gold"}
    aging = {"code": "aging_resource", "message": "m", "value": "gold"}
    # the warning the migration removes is read from the migration: it is its history, not ours
    sql_0012 = (MIGRATIONS_DIR / "0012_drop_resources.sql").read_text(encoding="utf-8")
    removed = re.search(r"item\.value IS NOT '(\w+)'", sql_0012)
    assert removed, "0012 no longer removes a warning"
    warnings = json.dumps([removed.group(1), "other"])
    stored = [
        {"level": "low", "factors": [fictional, stale]},
        {"level": "medium", "factors": [aging]},
        {"level": "low", "factors": [fictional]},
        {"level": "high", "factors": []},
    ]
    connection = connect(data_dir)
    try:
        connection.execute("INSERT INTO villages VALUES ('V', 0)")
        for reliability in stored:
            connection.execute(
                "INSERT INTO plans (village_id, created_at, now, input_hash, engine, profile, "
                "pack_id, proof, assignments, trace, warnings, params, body, explanations, "
                "reliability) VALUES ('V', 0, 0, 'h', 'rollout', 'repro', 'p', '{}', '[]', '[]', "
                "?, '{}', '{}', '{}', ?)",
                (warnings, json.dumps(reliability)),
            )
        connection.commit()
    finally:
        connection.close()

    with open_db(data_dir) as connection:
        rows = list(connection.execute("SELECT warnings, reliability FROM plans ORDER BY plan_id"))
    assert [json.loads(row[1]) for row in rows] == [
        {"level": "low", "factors": [fictional]},
        {"level": "high", "factors": []},
        {"level": "low", "factors": [fictional]},
        {"level": "high", "factors": []},
    ]
    assert [json.loads(row[0]) for row in rows] == [["other"]] * 4
