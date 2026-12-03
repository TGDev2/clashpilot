"""Acceptance tests for E37: the overdue actions of `GET .../recommendations/now`. Frozen with
the task.

Today `recommendations/now` lists only the planned starts at or after the clock: a start planned
at the `now` of the plan (17:03) and read one minute later (17:04) vanishes, the page says "wait"
and `farm_targets` forgets its cost. E37 lists those starts again as overdue actions.

Shapes that the task text leaves open are fixed here:

- An overdue start is a planned assignment (`status` "planned") of the latest plan whose `start`
  lies in `[plan.now, clock)` and whose task has no `task_started` entry in the journal of the
  plan's base. A start at the clock itself is a future action, as today.
- Each overdue start is one entry of `actions`, all of them before every other action (the wait
  and the starts of the next login), in non-decreasing planned start. Its `action` is the new
  value `"overdue"`, not `"start"`: the frozen E25 tests read the clock one hour after the plan and
  compare the `"start"` actions with the starts of the next login only
  (`test_the_floats_are_those_of_the_latest_plan_at_its_now_not_at_the_clock`), and every frozen
  filter on `action == "start"` keeps today's meaning. It carries the `task_id`, `name`, `end`,
  `lane` and `lane_slot` of its assignment and `overdue_since` = its planned start; `at` is free.
  Under `farm_mode` "on_demand" its `cost` is the cost of its payment in `farm_targets`.
- Every action carries the new key `overdue_since`: null on the wait and on the future starts.
  The other keys keep today's order, no other key is added, and the top-level keys of the answer
  are today's. `next_login_at` (outside the OpenAPI schema properties, E05 guard) stays the
  earliest planned start at or after the clock.
- `farm_targets` of an "on_demand" plan: `payments` also lists each overdue start (`at` = its
  planned start, `cost` = its effective cost) and `totals` counts them; `session_end` is today's.
  Read one hour after the plan, inside the same session, the targets are those read at the
  plan's `now`.
- "more than 24 h": an overdue start whose planned `end` satisfies `clock - end > 86400` is no
  longer listed (exactly 86400 s still is). The plan is then "signalled stale": `GET
  .../plans/latest` answers `stale: true` (the field the dashboard already shows); it stays false
  while no listed overdue start has expired so.
- A start marked as launched (`POST .../plans/{plan_id}/events` `task_started`) is in no action
  and no payment afterwards, whatever plan the replanning stores.
- "the answer is identical to today" without overdue start: the actions are today's (an optional
  wait at the clock, then a `"start"` per assignment starting at `next_login_at`) and every
  `overdue_since` is null.

Every API test runs engine `rollout`, profile `repro`, on the fictional pack
`backend/tests/fixtures/packs/fictional_pack_critical.json` and the export
`backend/tests/fixtures/exports/fictional_export_critical.json` (exported one hour before `NOW` =
2026-11-27T08:00:00Z, five builders). The plan computed at `NOW` starts five tasks at `NOW`
(four builders and the lab), the next start comes one day later.
"""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from clashpilot.api.app import create_app
from clashpilot.settings import Settings

HOUR = 3600
DAY = 24 * HOUR

BACKEND = Path(__file__).resolve().parents[2]
ROOT = BACKEND.parent
FIXTURES = BACKEND / "tests" / "fixtures"
CRITICAL_PACK = FIXTURES / "packs" / "fictional_pack_critical.json"
CRITICAL_EXPORT = FIXTURES / "exports" / "fictional_export_critical.json"
SCHEMA_TS = ROOT / "frontend" / "src" / "api" / "schema.d.ts"

NOW = 1_795_766_400  # 2026-11-27T08:00:00Z
EXPORTED_AT = NOW - HOUR
VILLAGE = "FICTIFCRIT"
ROUTE = "/api/villages/{village_id}/recommendations/now"

ENGINE = {"engine": "rollout", "profile": "repro"}
TRACKED = {**ENGINE, "farm_mode": "tracked"}
ON_DEMAND = {**ENGINE, "farm_mode": "on_demand"}

# Daily sleep 22:00 -> 07:00 UTC: at NOW (08:00) the player is awake until 22:00.
SLEEP = [{"weekday": None, "start": "22:00", "end": "07:00", "kind": "sleep"}]
AWAKE_SESSION_END = NOW + 14 * HOUR
ASLEEP_CLOCK = NOW + 15 * HOUR  # 23:00

OLD_ACTION_KEYS = [
    "task_id",
    "name",
    "action",
    "at",
    "end",
    "lane",
    "lane_slot",
    "why",
    "advantages",
    "drawbacks",
    "reliability",
    "counterfactual",
    "float_s",
    "critical",
    "date_gain_s",
    "cost",
]
OLD_ANSWER_KEYS = {
    "plan_id",
    "now",
    "timezone",
    "next_login_at",
    "fictional",
    "pack",
    "proof",
    "actions",
    "critical_alerts",
    "farm_targets",
}


def stock(value: int) -> dict[str, Any]:
    return {"value": value, "status": "confirmed", "as_of": NOW}


PLENTIFUL: dict[str, Any] = {
    "resources": {name: stock(10**9) for name in ("gold", "elixir", "dark_elixir")}
}


# --------------------------------------------------------------------------- HTTP fixture


class Clock:
    def __init__(self, now: int) -> None:
        self.now = now

    def __call__(self) -> int:
        return self.now


@dataclasses.dataclass
class Village:
    client: TestClient
    clock: Clock


def ok(response: Any, *codes: int) -> Any:
    assert response.status_code in (codes or (200,)), response.text
    return response.json()


def export_doc() -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(CRITICAL_EXPORT.read_text(encoding="utf-8"))
    doc["timestamp"] = EXPORTED_AT
    return doc


def profile_doc(weekly: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {
        "tz": "UTC",
        "weekly": [dict(window) for window in weekly],
        "exceptions": [],
        "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
    }


def village(
    tmp_path: Path,
    *,
    manual: Mapping[str, Any] | None = None,
    weekly: Sequence[Mapping[str, Any]] = (),
    clock: int = NOW,
) -> Village:
    timer = Clock(clock)
    settings = Settings(data_dir=tmp_path, frontend_dist=tmp_path / "no-dist")
    v = Village(TestClient(create_app(settings, clock=timer)), timer)
    pack: dict[str, Any] = json.loads(CRITICAL_PACK.read_text(encoding="utf-8"))
    ok(v.client.post("/api/gamedata/packs", json=pack), 200, 201)
    ok(v.client.put(f"/api/gamedata/packs/{pack['pack_id']}/active"))
    ok(
        v.client.post(
            "/api/villages/import",
            content=json.dumps(export_doc()).encode("utf-8"),
            headers={"content-type": "application/json"},
        ),
        200,
        201,
    )
    ok(v.client.put(f"/api/villages/{VILLAGE}/schedule", json=profile_doc(weekly)))
    if manual is not None:
        ok(v.client.put(f"/api/villages/{VILLAGE}/manual", json=dict(manual)))
    return v


def post_plan(v: Village, body: Mapping[str, Any]) -> dict[str, Any]:
    plan: dict[str, Any] = ok(v.client.post(f"/api/villages/{VILLAGE}/plans", json=dict(body)), 201)
    assert plan["now"] == v.clock.now
    return plan


def latest(v: Village) -> dict[str, Any]:
    plan: dict[str, Any] = ok(v.client.get(f"/api/villages/{VILLAGE}/plans/latest"))
    return plan


def recommendations(v: Village, at: int | None = None) -> dict[str, Any]:
    if at is not None:
        v.clock.now = at
    body: dict[str, Any] = ok(v.client.get(f"/api/villages/{VILLAGE}/recommendations/now"))
    assert body["now"] == v.clock.now
    return body


def tracked_village(tmp_path: Path) -> tuple[Village, dict[str, Any]]:
    v = village(tmp_path, manual=PLENTIFUL)
    return v, post_plan(v, TRACKED)


def on_demand_village(tmp_path: Path) -> tuple[Village, dict[str, Any]]:
    v = village(tmp_path, weekly=SLEEP)
    return v, post_plan(v, ON_DEMAND)


# --------------------------------------------------------------------------- expectations


def planned(plan: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [a for a in plan["assignments"] if a["status"] == "planned"]


def overdue_of(plan: Mapping[str, Any], clock: int) -> list[dict[str, Any]]:
    """The planned starts in `[plan.now, clock)` whose end is not more than a day before."""
    return [
        a for a in planned(plan) if plan["now"] <= a["start"] < clock and clock - a["end"] <= DAY
    ]


def expired_of(plan: Mapping[str, Any], clock: int) -> list[dict[str, Any]]:
    return [
        a for a in planned(plan) if plan["now"] <= a["start"] < clock and clock - a["end"] > DAY
    ]


def today_actions(plan: Mapping[str, Any], clock: int) -> tuple[list[tuple[str, str | None]], int]:
    """`(actions, next_login)` as today's code gives them: `(action, task_id)` of an optional
    wait, then one start per assignment starting at the earliest planned start >= clock."""
    future = [a for a in planned(plan) if a["start"] >= clock]
    next_login = min(a["start"] for a in future)
    actions: list[tuple[str, str | None]] = []
    if next_login > clock:
        actions.append(("wait", None))
    actions += sorted(("start", a["task_id"]) for a in future if a["start"] == next_login)
    return actions, next_login


def split(body: Mapping[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """`(overdue, others)`: the leading `"overdue"` actions, then the rest, which holds none."""
    actions: list[dict[str, Any]] = list(body["actions"])
    count = 0
    while count < len(actions) and actions[count]["action"] == "overdue":
        count += 1
    head, tail = actions[:count], actions[count:]
    assert all(a["action"] != "overdue" for a in tail), [a["action"] for a in actions]
    return head, tail


def shape(others: Sequence[Mapping[str, Any]]) -> list[tuple[str, str | None]]:
    """The future actions as `(action, task_id)`, the starts sorted as `today_actions` does."""
    waits = [(a["action"], a["task_id"]) for a in others if a["action"] == "wait"]
    starts = sorted((a["action"], a["task_id"]) for a in others if a["action"] != "wait")
    assert [a["action"] for a in others] == [a for a, _ in waits] + [a for a, _ in starts]
    return waits + starts


def check_keys(body: Mapping[str, Any]) -> None:
    assert set(body) == OLD_ANSWER_KEYS, sorted(set(body) ^ OLD_ANSWER_KEYS)
    for action in body["actions"]:
        assert set(action) == {*OLD_ACTION_KEYS, "overdue_since"}, sorted(action)
        assert [key for key in action if key in OLD_ACTION_KEYS] == OLD_ACTION_KEYS


def check_overdue(
    overdue: Sequence[Mapping[str, Any]], expected: Sequence[Mapping[str, Any]]
) -> None:
    by_task = {a["task_id"]: a for a in expected}
    assert sorted(a["task_id"] for a in overdue) == sorted(by_task), overdue
    since = [a["overdue_since"] for a in overdue]
    assert since == sorted(since), since
    for action in overdue:
        planned_row = by_task[action["task_id"]]
        assert action["overdue_since"] == planned_row["start"], action
        assert (action["name"], action["end"], action["lane"], action["lane_slot"]) == (
            planned_row["name"],
            planned_row["end"],
            planned_row["lane"],
            planned_row["lane_slot"],
        ), action


def payments(body: Mapping[str, Any]) -> list[dict[str, Any]]:
    targets = body["farm_targets"]
    assert targets is not None
    found: list[dict[str, Any]] = targets["payments"]
    return sorted(found, key=lambda p: (p["at"], p["task_id"]))


def positive(cost: Mapping[str, int]) -> dict[str, int]:
    return {name: amount for name, amount in cost.items() if amount}


# ============================================ 1. overdue starts come first, with overdue_since


def test_the_starts_planned_since_the_plan_now_come_first_with_overdue_since(
    tmp_path: Path,
) -> None:
    v, plan = tracked_village(tmp_path)
    clock = NOW + HOUR
    expected = overdue_of(plan, clock)
    # The five starts of NOW (17:03 in the report, read at 17:04).
    assert len(expected) == 5 and {a["start"] for a in expected} == {NOW}, expected

    body = recommendations(v, clock)

    check_keys(body)
    overdue, others = split(body)
    check_overdue(overdue, expected)
    future, next_login = today_actions(plan, clock)
    assert shape(others) == future
    assert all(a["overdue_since"] is None for a in others), others
    assert body["next_login_at"] == next_login
    wait = others[0]
    assert (wait["action"], wait["at"]) == ("wait", clock)


def test_a_start_planned_at_the_clock_is_a_future_action(tmp_path: Path) -> None:
    v, plan = tracked_village(tmp_path)
    later = min(a["start"] for a in planned(plan) if a["start"] > NOW)
    expected = overdue_of(plan, later)
    assert expected and all(a["start"] < later for a in expected), expected

    body = recommendations(v, later)

    check_keys(body)
    overdue, others = split(body)
    check_overdue(overdue, expected)
    future, next_login = today_actions(plan, later)
    assert next_login == later and future[0][0] == "start", future
    assert shape(others) == future
    assert all(a["overdue_since"] is None for a in others), others


def test_the_overdue_starts_of_an_on_demand_plan_carry_their_cost(tmp_path: Path) -> None:
    v, plan = on_demand_village(tmp_path)
    clock = NOW + HOUR
    expected = overdue_of(plan, clock)
    assert expected, plan["assignments"]

    body = recommendations(v, clock)

    overdue, _ = split(body)
    check_overdue(overdue, expected)
    paid = {p["task_id"]: p for p in payments(body)}
    for action in overdue:
        assert action["cost"] is not None, action
        assert positive(action["cost"]) == positive(paid[action["task_id"]]["cost"]), action


# ============================================ 2. overdue costs count in farm_targets


def test_the_overdue_costs_count_in_the_farm_targets_at_their_planned_time(
    tmp_path: Path,
) -> None:
    v, plan = on_demand_village(tmp_path)
    at_plan = recommendations(v, NOW)["farm_targets"]
    assert at_plan is not None and at_plan["session_end"] == AWAKE_SESSION_END
    at_now = [p for p in at_plan["payments"] if p["at"] == NOW]
    assert at_now and positive(at_plan["totals"]), at_plan

    body = recommendations(v, NOW + HOUR)

    targets = body["farm_targets"]
    assert targets is not None
    assert targets["session_end"] == at_plan["session_end"]
    reference = sorted(at_plan["payments"], key=lambda p: (p["at"], p["task_id"]))
    assert [{**p, "cost": positive(p["cost"])} for p in payments(body)] == [
        {**p, "cost": positive(p["cost"])} for p in reference
    ]
    assert positive(targets["totals"]) == positive(at_plan["totals"])
    overdue_ids = {a["task_id"] for a in overdue_of(plan, NOW + HOUR)}
    assert {p["task_id"] for p in at_now} == overdue_ids


# ============================================ 3. a start marked as launched is gone


def test_a_start_marked_as_launched_is_neither_an_action_nor_a_payment(tmp_path: Path) -> None:
    v, plan = on_demand_village(tmp_path)
    clock = NOW + HOUR
    before = recommendations(v, clock)
    overdue, _ = split(before)
    assert overdue, before["actions"]
    launched = overdue[0]["task_id"]
    assert launched in {p["task_id"] for p in payments(before)}

    event = {"type": "task_started", "task_id": launched, "at": NOW}
    ok(v.client.post(f"/api/villages/{VILLAGE}/plans/{plan['plan_id']}/events", json=event))
    journal = ok(v.client.get(f"/api/villages/{VILLAGE}/journal"))
    assert [(e["type"], e["task_id"]) for e in journal] == [("task_started", launched)]

    for at in (clock, clock + HOUR):
        body = recommendations(v, at)
        check_keys(body)
        assert launched not in {a["task_id"] for a in body["actions"]}, body["actions"]
        assert launched not in {p["task_id"] for p in payments(body)}


# ============================================ 4. more than 24 h after its end: dropped, stale


def test_an_overdue_start_ended_more_than_a_day_ago_is_dropped_and_the_plan_is_stale(
    tmp_path: Path,
) -> None:
    v, plan = tracked_village(tmp_path)
    first_end = min(a["end"] for a in planned(plan) if a["start"] == NOW)
    ended = {a["task_id"] for a in planned(plan) if a["start"] == NOW and a["end"] == first_end}
    assert latest(v)["stale"] is False

    # Exactly 24 h after its end: still listed, the plan is not stale.
    edge = first_end + DAY
    assert expired_of(plan, edge) == []
    body = recommendations(v, edge)
    overdue, _ = split(body)
    check_overdue(overdue, overdue_of(plan, edge))
    assert ended <= {a["task_id"] for a in overdue}
    assert latest(v)["stale"] is False

    # One second later: dropped, and the plan is signalled stale.
    beyond = edge + 1
    assert {a["task_id"] for a in expired_of(plan, beyond)} == ended
    body = recommendations(v, beyond)
    check_keys(body)
    overdue, others = split(body)
    check_overdue(overdue, overdue_of(plan, beyond))
    assert not ended & {a["task_id"] for a in body["actions"]}, body["actions"]
    assert all(a["overdue_since"] is None for a in others), others
    assert latest(v)["stale"] is True


def test_listed_overdue_starts_leave_the_plan_fresh(tmp_path: Path) -> None:
    v, _ = tracked_village(tmp_path)
    body = recommendations(v, NOW + HOUR)
    overdue, _ = split(body)
    assert overdue, body["actions"]
    assert latest(v)["stale"] is False


# ============================================ 5. without overdue start, today's answer


def assert_today_s_answer(body: Mapping[str, Any], plan: Mapping[str, Any], clock: int) -> None:
    check_keys(body)
    assert all(a["action"] in ("start", "wait") for a in body["actions"]), body["actions"]
    assert all(a["overdue_since"] is None for a in body["actions"]), body["actions"]
    future, next_login = today_actions(plan, clock)
    assert shape(body["actions"]) == future
    assert body["next_login_at"] == next_login
    for action in body["actions"]:
        if action["action"] == "start":
            assert action["at"] == next_login, action


def test_at_the_plan_now_the_answer_is_today_s(tmp_path: Path) -> None:
    v, plan = tracked_village(tmp_path)
    assert_today_s_answer(recommendations(v, NOW), plan, NOW)


def test_between_the_plan_now_and_its_first_start_the_answer_is_today_s(
    tmp_path: Path,
) -> None:
    # Planned at 23:00, asleep: every start waits for 07:00, nothing is due at 23:30.
    v = village(tmp_path, weekly=SLEEP, clock=ASLEEP_CLOCK)
    plan = post_plan(v, ON_DEMAND)
    clock = ASLEEP_CLOCK + HOUR // 2
    assert overdue_of(plan, clock) == [] and expired_of(plan, clock) == []
    reference = recommendations(v, ASLEEP_CLOCK)

    body = recommendations(v, clock)

    assert_today_s_answer(body, plan, clock)
    assert body["actions"][0]["action"] == "wait"
    assert body["farm_targets"] == reference["farm_targets"]
    assert latest(v)["stale"] is False


# ============================================ API description


def referenced(schema: Mapping[str, Any], node: Any, seen: set[str]) -> Iterator[tuple[str, Any]]:
    """`(name, property schema)` reachable from `node` through the `$ref` of the document."""
    if isinstance(node, dict):
        reference = node.get("$ref")
        if isinstance(reference, str) and reference not in seen:
            seen.add(reference)
            name = reference.rsplit("/", 1)[-1]
            yield from referenced(schema, schema["components"]["schemas"][name], seen)
        yield from node.get("properties", {}).items()
        for value in node.values():
            yield from referenced(schema, value, seen)
    elif isinstance(node, list):
        for value in node:
            yield from referenced(schema, value, seen)


def test_the_openapi_document_declares_overdue_since_and_the_overdue_action(
    tmp_path: Path,
) -> None:
    v = village(tmp_path)
    schema = ok(v.client.get("/openapi.json"))
    answer = schema["paths"][ROUTE]["get"]["responses"]["200"]

    found = list(referenced(schema, answer, set()))
    names = {name for name, _ in found}

    assert "overdue_since" in names
    assert "overdue" in json.dumps([prop for name, prop in found if name == "action"])
    forbidden = re.compile(
        r"password|passwd|mot_?de_?passe|supercell_?id|username|login|e_?mail|credential",
        re.IGNORECASE,
    )
    assert sorted(name for name in names if forbidden.search(name)) == []


def test_the_generated_client_schema_holds_overdue_since() -> None:
    generated = SCHEMA_TS.read_text(encoding="utf-8")
    assert re.search(r"\boverdue_since\??:", generated), "run node scripts/gen-api.mjs"
    assert re.search(r"\"overdue\"", generated), "run node scripts/gen-api.mjs"
