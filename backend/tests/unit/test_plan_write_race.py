"""C11: plan writes check again, in their own transaction, what the computation read.

Complements `test_concurrent_plan_writes.py` (same village, same requests). Guarantees covered here:

- two concurrent `task_started` events on the same plan, both past the latest plan check: one
  answers 200, the other 409 `plan_outdated`; one journal entry and one more plan row;
- a POST plans whose base journal gets an entry during the computation answers 201 after a
  second `create_plan` call that read the new journal; its plan is the latest one and shows the
  started task `frozen`;
- a POST plans whose base journal changes during each of three computations answers 409
  `plan_outdated` and stores no plan;
- an entry of the other base (builder for a home plan) does not restart the computation, and a
  dry run event writes nothing and restarts nothing.

`create_plan` and `replan` are replaced on the router module, as the audit probe does.
"""

from __future__ import annotations

import dataclasses
import datetime
import json
import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from clashpilot.api.app import create_app
from clashpilot.api.routers import plans as plans_router
from clashpilot.planning.journal import JournalEntry
from clashpilot.planning.service import DEFAULT_OBJECTIVE, PlanInputs
from clashpilot.settings import Settings
from clashpilot.storage import journal as journal_store
from clashpilot.storage.db import DB_FILENAME, open_db
from support.problems import TEST_CONFIG

TESTS = Path(__file__).resolve().parents[1]
NOW = int(datetime.datetime(2026, 11, 9, 8, 0, tzinfo=datetime.UTC).timestamp())
VILLAGE = "FICTIF11"
CANNON_TO_3 = "9000004:0:3"
PLAN_BODY = {"horizon_days": 7, "engine": "rollout", "profile": "repro"}
WAIT_S = 15


def _export() -> dict[str, Any]:
    return {
        "tag": "#FICTIF11",
        "timestamp": NOW - 3600,
        "buildings": [
            {"data": 9000001, "lvl": 2},
            {"data": 9000002, "lvl": 1},
            {"data": 9000002, "lvl": 1},
            {"data": 9000003, "lvl": 1},
            {"data": 9000004, "lvl": 2},
        ],
        "units": [{"data": 9000007, "lvl": 1}],
        "heroes": [{"data": 9000006, "lvl": 1, "timer": 5000}],
    }


def _manual() -> dict[str, Any]:
    rate = {"low": 500, "expected": 1000, "high": 1500}
    res = {"status": "confirmed", "as_of": NOW - 3600}
    return {
        "resources": {
            "gold": {"value": 100000, **res},
            "elixir": {"value": 50000, **res},
            "dark_elixir": {"value": 5000, **res},
        },
        "builders_total": 3,
        "farm_rate": {"gold": rate, "elixir": rate, "dark_elixir": rate},
        "magic_items": {},
    }


def _setup(tmp_path: Path) -> tuple[TestClient, int]:
    settings = Settings(
        data_dir=tmp_path,
        frontend_dist=tmp_path / "no-dist",
        planner_overrides=dataclasses.asdict(TEST_CONFIG),
    )
    client = TestClient(create_app(settings, clock=lambda: NOW))
    pack = json.loads((TESTS / "fixtures/packs/fictional_pack_items.json").read_text("utf-8"))
    assert client.post("/api/gamedata/packs", json=pack).status_code in (200, 201)
    assert client.put(f"/api/gamedata/packs/{pack['pack_id']}/active").status_code == 200
    body = json.dumps(_export()).encode()
    imported = client.post(
        "/api/villages/import", content=body, headers={"content-type": "application/json"}
    )
    assert imported.status_code in (200, 201), imported.text
    assert client.put(f"/api/villages/{VILLAGE}/manual", json=_manual()).status_code == 200
    profile = {
        "tz": "Europe/Paris",
        "weekly": [{"weekday": None, "start": "23:00", "end": "07:00", "kind": "sleep"}],
        "exceptions": [],
        "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
    }
    assert client.put(f"/api/villages/{VILLAGE}/schedule", json=profile).status_code == 200
    created = client.post(f"/api/villages/{VILLAGE}/plans", json=PLAN_BODY)
    assert created.status_code == 201, created.text
    return client, created.json()["plan_id"]


def _plan_rows(tmp_path: Path) -> int:
    connection = sqlite3.connect(tmp_path / DB_FILENAME)
    try:
        (count,) = connection.execute(
            "SELECT COUNT(*) FROM plans WHERE village_id = ?", (VILLAGE,)
        ).fetchone()
    finally:
        connection.close()
    return int(count)


def _builder_plan(tmp_path: Path) -> int:
    """A stored plan row of the builder base, so that a journal entry can belong to that base."""
    with open_db(tmp_path) as connection:
        cursor = connection.execute(
            "INSERT INTO plans (village_id, created_at, now, input_hash, engine, profile, "
            "pack_id, proof, assignments, trace, warnings, params, body, explanations, "
            "reliability, base) VALUES (?, ?, ?, 'h', 'rollout', 'repro', 'p', '{}', '[]', "
            "'[]', '[]', ?, '{}', '{}', '{}', 'builder')",
            (
                VILLAGE,
                NOW,
                NOW,
                json.dumps({**PLAN_BODY, "base": "builder"}),
            ),
        )
        assert cursor.lastrowid is not None
        return cursor.lastrowid


def _add_priority_entry(tmp_path: Path, plan_id: int) -> None:
    """One journal entry tied to `plan_id` (so to its base), written in its own connection."""
    entry = JournalEntry(
        entry_id=0,
        type="priority_changed",
        at=NOW,
        task_id=None,
        payload={"objective": dataclasses.asdict(DEFAULT_OBJECTIVE)},
    )
    with open_db(tmp_path) as connection:
        journal_store.add_entry(connection, VILLAGE, entry, plan_id, NOW)


def _inputs_of(args: tuple[Any, ...], kwargs: dict[str, Any]) -> PlanInputs:
    inputs = args[0] if args else kwargs["inputs"]
    assert isinstance(inputs, PlanInputs)
    return inputs


def _started_ids(inputs: PlanInputs) -> list[str | None]:
    return [entry.task_id for entry in inputs.journal if entry.type == "task_started"]


def _post_plan_in_thread(client: TestClient) -> tuple[threading.Thread, list[httpx.Response]]:
    out: list[httpx.Response] = []

    def post() -> None:
        out.append(client.post(f"/api/villages/{VILLAGE}/plans", json=PLAN_BODY))

    thread = threading.Thread(target=post)
    thread.start()
    return thread, out


def _held_create(
    calls: list[PlanInputs], read_done: threading.Event, release: threading.Event
) -> Callable[..., Any]:
    """`create_plan` counting its calls; the first one waits for `release` before computing."""
    real_create = plans_router.create_plan

    def held(*args: Any, **kwargs: Any) -> Any:
        calls.append(_inputs_of(args, kwargs))
        if len(calls) == 1:
            read_done.set()
            assert release.wait(WAIT_S)
        return real_create(*args, **kwargs)

    return held


def test_two_concurrent_starts_give_one_200_and_one_plan_outdated(
    tmp_path: Path, monkeypatch: Any
) -> None:
    client, plan_id = _setup(tmp_path)
    rows_before = _plan_rows(tmp_path)

    real_replan = plans_router.replan
    barrier = threading.Barrier(2, timeout=WAIT_S)

    def held_replan(*args: Any, **kwargs: Any) -> Any:
        barrier.wait()  # both requests passed the latest plan check before either one writes
        return real_replan(*args, **kwargs)

    monkeypatch.setattr(plans_router, "replan", held_replan)
    responses: list[httpx.Response] = []

    def post() -> None:
        responses.append(
            client.post(
                f"/api/villages/{VILLAGE}/plans/{plan_id}/events",
                json={"type": "task_started", "task_id": CANNON_TO_3, "at": NOW},
            )
        )

    threads = [threading.Thread(target=post) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(WAIT_S)
    monkeypatch.undo()

    statuses = sorted(response.status_code for response in responses)
    assert statuses == [200, 409], f"concurrent starts both answered: {statuses}"
    loser = next(response for response in responses if response.status_code == 409)
    assert loser.json()["detail"]["code"] == "plan_outdated", loser.text
    journal = client.get(f"/api/villages/{VILLAGE}/journal").json()
    assert [row["type"] for row in journal].count("task_started") == 1
    assert _plan_rows(tmp_path) == rows_before + 1


def test_a_journal_entry_during_the_computation_computes_again_with_the_new_journal(
    tmp_path: Path, monkeypatch: Any
) -> None:
    client, plan_id = _setup(tmp_path)
    calls: list[PlanInputs] = []
    read_done, event_done = threading.Event(), threading.Event()
    monkeypatch.setattr(plans_router, "create_plan", _held_create(calls, read_done, event_done))

    thread, out = _post_plan_in_thread(client)
    assert read_done.wait(WAIT_S)
    event = client.post(
        f"/api/villages/{VILLAGE}/plans/{plan_id}/events",
        json={"type": "task_started", "task_id": CANNON_TO_3, "at": NOW},
    )
    assert event.status_code == 200, event.text
    event_done.set()
    thread.join(WAIT_S)
    monkeypatch.undo()

    assert [response.status_code for response in out] == [201], [r.text for r in out]
    assert len(calls) == 2, f"create_plan called {len(calls)} time(s), not again after the event"
    assert CANNON_TO_3 not in _started_ids(calls[0])
    assert CANNON_TO_3 in _started_ids(calls[1]), "the second computation did not read the journal"
    created = out[0].json()["plan_id"]
    latest = client.get(f"/api/villages/{VILLAGE}/plans/latest").json()
    assert latest["plan_id"] == created
    cannon = [a.get("status") for a in latest["assignments"] if a["task_id"] == CANNON_TO_3]
    assert cannon == ["frozen"]


def test_a_journal_changing_during_three_computations_gives_plan_outdated(
    tmp_path: Path, monkeypatch: Any
) -> None:
    client, plan_id = _setup(tmp_path)
    rows_before = _plan_rows(tmp_path)
    real_create = plans_router.create_plan
    calls: list[PlanInputs] = []

    def changing_create(*args: Any, **kwargs: Any) -> Any:
        calls.append(_inputs_of(args, kwargs))
        _add_priority_entry(tmp_path, plan_id)  # the home journal changes during each computation
        return real_create(*args, **kwargs)

    monkeypatch.setattr(plans_router, "create_plan", changing_create)
    response = client.post(f"/api/villages/{VILLAGE}/plans", json=PLAN_BODY)
    monkeypatch.undo()

    assert response.status_code == 409, (
        f"journal changed during every computation, plan still stored: {response.status_code}"
    )
    assert response.json()["detail"]["code"] == "plan_outdated", response.text
    assert len(calls) == 3
    assert _plan_rows(tmp_path) == rows_before


def test_an_entry_of_the_other_base_does_not_compute_again(
    tmp_path: Path, monkeypatch: Any
) -> None:
    client, _ = _setup(tmp_path)
    builder_plan = _builder_plan(tmp_path)
    calls: list[PlanInputs] = []
    read_done, entry_done = threading.Event(), threading.Event()
    monkeypatch.setattr(plans_router, "create_plan", _held_create(calls, read_done, entry_done))

    thread, out = _post_plan_in_thread(client)
    assert read_done.wait(WAIT_S)
    _add_priority_entry(tmp_path, builder_plan)  # an entry of the builder base journal
    entry_done.set()
    thread.join(WAIT_S)
    monkeypatch.undo()

    assert [response.status_code for response in out] == [201], [r.text for r in out]
    assert len(calls) == 1
    journal = f"/api/villages/{VILLAGE}/journal"
    assert len(client.get(journal, params={"base": "builder"}).json()) == 1
    assert client.get(journal).json() == []


def test_a_dry_run_event_writes_nothing_and_does_not_compute_again(
    tmp_path: Path, monkeypatch: Any
) -> None:
    client, plan_id = _setup(tmp_path)
    rows_before = _plan_rows(tmp_path)
    calls: list[PlanInputs] = []
    read_done, event_done = threading.Event(), threading.Event()
    monkeypatch.setattr(plans_router, "create_plan", _held_create(calls, read_done, event_done))

    thread, out = _post_plan_in_thread(client)
    assert read_done.wait(WAIT_S)
    event = client.post(
        f"/api/villages/{VILLAGE}/plans/{plan_id}/events",
        json={"type": "task_started", "task_id": CANNON_TO_3, "at": NOW, "dry_run": True},
    )
    assert event.status_code == 200, event.text
    assert event.json()["plan_id"] is None
    event_done.set()
    thread.join(WAIT_S)
    monkeypatch.undo()

    assert [response.status_code for response in out] == [201], [r.text for r in out]
    assert len(calls) == 1
    assert client.get(f"/api/villages/{VILLAGE}/journal").json() == []
    assert _plan_rows(tmp_path) == rows_before + 1
