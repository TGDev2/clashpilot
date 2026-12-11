"""Audit C11: plan writes check the latest plan in one connection and write in another one.

`_replan` and `_create` read the latest plan and the journal, run the engine (up to 60 s), then
write in a new connection without checking again. Two concurrent events are both recorded (the
cost is paid twice), and a POST plans computed before an event is stored after it, so the latest
plan shows a started task as planned.
"""

from __future__ import annotations

import dataclasses
import datetime
import json
import threading
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from clashpilot.api.app import create_app
from clashpilot.api.routers import plans as plans_router
from clashpilot.settings import Settings
from support.problems import TEST_CONFIG

TESTS = Path(__file__).resolve().parents[1]
NOW = int(datetime.datetime(2026, 11, 9, 8, 0, tzinfo=datetime.UTC).timestamp())
VILLAGE = "FICTIF11"
CANNON_TO_3 = "9000004:0:3"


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
    created = client.post(
        f"/api/villages/{VILLAGE}/plans",
        json={"horizon_days": 7, "engine": "rollout", "profile": "repro"},
    )
    assert created.status_code == 201, created.text
    plan_id = created.json()["plan_id"]
    return client, plan_id


def test_two_concurrent_task_started_are_not_both_recorded(
    tmp_path: Path, monkeypatch: Any
) -> None:
    client, plan_id = _setup(tmp_path)

    real_replan = plans_router.replan
    barrier = threading.Barrier(2, timeout=30)

    def held_replan(*args: Any, **kwargs: Any) -> Any:
        barrier.wait()  # both requests passed the "latest plan" check before either one writes
        return real_replan(*args, **kwargs)

    monkeypatch.setattr(plans_router, "replan", held_replan)
    statuses: list[int] = []

    def post() -> None:
        response = client.post(
            f"/api/villages/{VILLAGE}/plans/{plan_id}/events",
            json={"type": "task_started", "task_id": CANNON_TO_3, "at": NOW},
        )
        statuses.append(response.status_code)

    threads = [threading.Thread(target=post) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    monkeypatch.undo()

    journal = client.get(f"/api/villages/{VILLAGE}/journal").json()
    started = [row for row in journal if row["type"] == "task_started"]
    assert len(started) == 1, (
        f"AUDIT-C11 duplicate start: statuses={statuses} journal={len(started)}"
    )


def test_plan_computed_before_an_event_does_not_become_the_latest_after_it(
    tmp_path: Path, monkeypatch: Any
) -> None:
    client, plan_id = _setup(tmp_path)

    real_create = plans_router.create_plan
    read_done = threading.Event()
    event_done = threading.Event()

    def held_create(*args: Any, **kwargs: Any) -> Any:
        read_done.set()  # the inputs (export, journal) are read: the engine now "runs"
        assert event_done.wait(30)
        return real_create(*args, **kwargs)

    monkeypatch.setattr(plans_router, "create_plan", held_create)
    out: list[int] = []

    def post_plan() -> None:
        r = client.post(
            f"/api/villages/{VILLAGE}/plans",
            json={"horizon_days": 7, "engine": "rollout", "profile": "repro"},
        )
        out.append(r.status_code)

    thread = threading.Thread(target=post_plan)
    thread.start()
    assert read_done.wait(30)
    monkeypatch.setattr(plans_router, "create_plan", real_create)
    event = client.post(
        f"/api/villages/{VILLAGE}/plans/{plan_id}/events",
        json={"type": "task_started", "task_id": CANNON_TO_3, "at": NOW},
    )
    assert event.status_code == 200, event.text
    event_done.set()
    thread.join(60)
    assert out == [201], out

    latest = client.get(f"/api/villages/{VILLAGE}/plans/latest").json()
    cannon = [a for a in latest["assignments"] if a["task_id"] == CANNON_TO_3]
    started = [row for row in client.get(f"/api/villages/{VILLAGE}/journal").json()]
    status = [a.get("status") for a in cannon]
    assert status == ["frozen"], (
        f"AUDIT-C11 started task lost: latest plan {latest['plan_id']} status={status} "
        f"journal={len(started)}"
    )
