"""Acceptance tests for T07: the journal, the scenarios and the advisor without economy. Frozen
with the task.

Guarantees:

- `POST .../plans/{plan_id}/events` with `type: "resources_corrected"` answers 422
  `invalid_event`, and `/openapi.json` no longer holds `ResourcesCorrectedIn`.
- A pack rule `rune_*` is no longer recognised: `item_rule` answers None for it, `POST
  .../items/compare` with that item answers `status: "unsupported"`, and the event using such an
  item answers 422 `unsupported_item`.
- After a `task_started` event, the journal row has a `payload` whose keys are exactly `lane`,
  `lane_slot`, `end`.
- `POST .../gems/compare`: a `gem_finish` option gives its price in gems and is never refused for
  lack of gems; the answer has no `helpers` key any more, and `/openapi.json` no longer holds
  `HelperOptionOut`.
- The consequences of an advisor option no longer carry `resource`, `before`, `after`: the code
  `resource_filled` no longer exists; `job_shortened` is unchanged.
- The figures of a scenario and of `POST .../scenarios/compare` no longer have `remaining_cost`; a
  `start_now` or `start_at` scenario is never `infeasible` with the reason `insufficient_funds`;
  the prerequisite and slot reasons stay.
- Books and potions keep their effect.

Readings fixed here:

- Every call goes through HTTP on the frozen fictional pack `fictional_pack_items.json` (its rules
  `book_of_building`, `builder_potion`, `research_potion`, `rune_of_gold`, `gem_finish`,
  `helper_upgrade`), read as is, and an invented export: town hall 2, two huts, a lab, a gold
  storage (so that a rune would have a storage to fill), a cannon running
  until 25 minutes after now on the builder lane, the hero running until three hours after now in
  the lab. The manual input holds the number of builders alone and no test types a stock, an
  income or any other resource key (SPEC 6): a stock of gems cannot be typed, so "never refused
  for lack of gems" reads as: every running job whose time left a rate of `gem_finish` covers has
  its `gem_finish` option, and no reason of the answer has the code `not_enough_gems`.
- "`item_rule` answers None": `clashpilot.gamedata.rules.item_rule` on the pack loaded by
  `clashpilot.gamedata.pack.load_pack`, for the key `rune_of_gold` the pack holds.
- "the event using such an item": `item_used` with `item: "rune_of_gold"` and no task.
- "the code `resource_filled` no longer exists": no consequence of an item or gems comparison has
  it, and `/openapi.json` no longer names it. "`job_shortened` is unchanged": its consequence
  still carries `code`, `message`, `task_id`, `end_before`, `end_after`, with the job's end
  without the option and with it.
- "the figures of a scenario": the rows of `POST .../scenarios/compare` (the real plan's and each
  scenario's), and the schemas `PlanFiguresOut` and `ScenarioFiguresOut` of `/openapi.json`.
- "never `insufficient_funds`": a `start_now` scenario of each task the latest plan plans, and a
  `start_at` of each at the plan's `now`, never answer that reason. "the prerequisite and slot
  reasons stay": `start_now` of the troop, whose laboratory level is not done, is `infeasible`
  with `missing_prerequisite`; `start_at` of the laboratory at the plan's `horizon_end` is
  `infeasible` with `no_slot`.
- "Books and potions keep their effect", read through `POST .../items/compare`: the book option
  on the running cannon ends it at the use instant (`end_after` = `at`); the builder potion used
  at now ends it as the pack's potion rule computes (`at + ceil(left / m)` when `left <= D * m`),
  and moves no lab job.
"""

from __future__ import annotations

import dataclasses
import datetime
import importlib.util
import json
import math
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from fastapi.testclient import TestClient

from clashpilot.api.app import create_app
from clashpilot.settings import Settings

MINUTE = 60
HOUR = 3600

BACKEND = Path(__file__).resolve().parents[2]
TESTS = BACKEND / "tests"
ITEMS_PACK = TESTS / "fixtures" / "packs" / "fictional_pack_items.json"
SUPPORT_PROBLEMS = TESTS / "support" / "problems.py"

PARIS = "Europe/Paris"
# 2026-11-09T09:00 in Paris (CET, UTC+1): a whole day of play before the 23:00 sleep.
NOW = int(datetime.datetime(2026, 11, 9, 8, 0, tzinfo=datetime.UTC).timestamp())
EXPORTED_AT = NOW - HOUR
TAG = "#FICTIF07"
VILLAGE = "FICTIF07"
URL = f"/api/villages/{VILLAGE}"

# Ids of the fictional items pack.
TOWN_HALL = 9000001
HUT = 9000002
LAB = 9000003
CANNON = 9000004
STORAGE = 9000005
HERO = 9000006
TROOP = 9000007

CANNON_END = NOW + 25 * MINUTE  # builder lane, cannon 2 -> 3
HERO_END = NOW + 3 * HOUR  # lab lane, hero 1 -> 2
CANNON_TASK = f"{CANNON}:0:3"
HERO_TASK = f"{HERO}:0:2"
RUNNING = {CANNON_TASK: CANNON_END, HERO_TASK: HERO_END}
LAB_TASK = f"{LAB}:0:2"  # builder lane; the troop's level 2 needs it
TROOP_TASK = f"{TROOP}:0:2"

RUNE = "rune_of_gold"
PLAN_REQUEST = {"horizon_days": 30, "engine": "rollout", "profile": "repro"}
ENGINE = {"engine": "rollout", "profile": "repro"}
TASK_STARTED_PAYLOAD = {"lane", "lane_slot", "end"}
JOB_SHORTENED_KEYS = {"code", "message", "task_id", "end_before", "end_after"}
REMOVED_CONSEQUENCE_KEYS = ("resource", "before", "after")


# --------------------------------------------------------------------------- support


def support() -> ModuleType:
    """`backend/tests/support/problems.py`, loaded from its path."""
    name = "t07_acceptance_support_problems"
    if name in sys.modules:
        return sys.modules[name]
    assert SUPPORT_PROBLEMS.is_file(), f"{SUPPORT_PROBLEMS} is missing"
    spec = importlib.util.spec_from_file_location(name, SUPPORT_PROBLEMS)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses defined there look their module up
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[name]
        raise
    return module


def items_pack() -> dict[str, Any]:
    pack: dict[str, Any] = json.loads(ITEMS_PACK.read_text(encoding="utf-8"))
    return pack


def running_job(data_id: int, level: int, finish_at: int) -> dict[str, Any]:
    """An upgrade from `level` in progress at the export, ending at `finish_at`."""
    return {"data": data_id, "lvl": level, "timer": finish_at - EXPORTED_AT}


def export_doc() -> dict[str, Any]:
    return {
        "tag": TAG,
        "timestamp": EXPORTED_AT,
        "buildings": [
            {"data": TOWN_HALL, "lvl": 2},
            {"data": HUT, "lvl": 1},
            {"data": HUT, "lvl": 1},
            {"data": LAB, "lvl": 1},
            running_job(CANNON, 2, CANNON_END),
            {"data": STORAGE, "lvl": 1},
        ],
        "units": [{"data": TROOP, "lvl": 1}],
        "heroes": [running_job(HERO, 1, HERO_END)],
    }


PROFILE = {
    "tz": PARIS,
    "weekly": [{"weekday": None, "start": "23:00", "end": "07:00", "kind": "sleep"}],
    "exceptions": [],
    "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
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


def village(data_dir: Path) -> Village:
    """The items pack (active), the export, the builder count, the schedule and a plan."""
    data_dir.mkdir(parents=True, exist_ok=True)
    clock = Clock(NOW)
    settings = Settings(
        data_dir=data_dir,
        frontend_dist=data_dir / "no-dist",
        planner_overrides=dataclasses.asdict(support().TEST_CONFIG),
    )
    v = Village(TestClient(create_app(settings, clock=clock)), clock)
    pack = items_pack()
    ok(v.client.post("/api/gamedata/packs", json=pack), 200, 201)
    ok(v.client.put(f"/api/gamedata/packs/{pack['pack_id']}/active"))
    found = ok(
        v.client.post(
            "/api/villages/import",
            content=json.dumps(export_doc()).encode("utf-8"),
            headers={"content-type": "application/json"},
        ),
        200,
        201,
    )
    assert found["village_id"] == VILLAGE, found
    ok(v.client.put(f"{URL}/manual", json={"builders_total": 3}))
    ok(v.client.put(f"{URL}/schedule", json=PROFILE))
    ok(v.client.post(f"{URL}/plans", json=PLAN_REQUEST), 201)
    return v


@pytest.fixture(scope="module")
def shared(tmp_path_factory: pytest.TempPathFactory) -> Village:
    """The village the comparisons only read (they store no plan nor event)."""
    return village(tmp_path_factory.mktemp("t07-shared"))


def latest(v: Village) -> dict[str, Any]:
    body: dict[str, Any] = ok(v.client.get(f"{URL}/plans/latest"))
    return body


def post_event(v: Village, body: Mapping[str, Any]) -> Any:
    plan_id = latest(v)["plan_id"]
    return v.client.post(f"{URL}/plans/{plan_id}/events", json=dict(body))


def error_code(response: Any) -> str:
    detail: dict[str, Any] = response.json()["detail"]
    assert isinstance(detail.get("message"), str) and detail["message"], detail
    code: str = detail["code"]
    return code


def journal(v: Village) -> list[dict[str, Any]]:
    body = ok(v.client.get(f"{URL}/journal"))
    rows: list[dict[str, Any]] = body["entries"] if isinstance(body, dict) else body
    return rows


def openapi(v: Village) -> dict[str, Any]:
    document: dict[str, Any] = ok(v.client.get("/openapi.json"))
    return document


def compare_item(v: Village, item: str) -> dict[str, Any]:
    body: dict[str, Any] = ok(v.client.post(f"{URL}/items/compare", json={"item": item, **ENGINE}))
    return body


def compare_gems(v: Village) -> dict[str, Any]:
    body: dict[str, Any] = ok(v.client.post(f"{URL}/gems/compare", json=dict(ENGINE)))
    return body


def scenario(v: Village, name: str, overlay: Mapping[str, Any]) -> dict[str, Any]:
    body = {"name": name, "overlays": [dict(overlay)], **ENGINE}
    answer: dict[str, Any] = ok(v.client.post(f"{URL}/scenarios", json=body), 201)
    return answer


def codes(reasons: list[dict[str, Any]]) -> list[str]:
    return [reason["code"] for reason in reasons]


def consequences(answer: Mapping[str, Any]) -> Iterator[dict[str, Any]]:
    for option in answer["options"]:
        yield from option["consequences"]


def gem_rates() -> list[dict[str, int]]:
    rates: list[dict[str, int]] = items_pack()["rules"]["gem_finish"]["rates"]
    return sorted(rates, key=lambda rate: rate["up_to_s"])


def gems_for(left: int) -> int | None:
    for rate in gem_rates():
        if left <= rate["up_to_s"]:
            return rate["gems"]
    return None


def use_option(answer: Mapping[str, Any], task_id: str | None) -> dict[str, Any]:
    found = [o for o in answer["options"] if o["kind"] == "use" and o["task_id"] == task_id]
    assert found, answer["options"]
    option: dict[str, Any] = found[0]
    return option


def shortened(option: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The `job_shortened` consequences of an option, by task id."""
    return {c["task_id"]: c for c in option["consequences"] if c["code"] == "job_shortened"}


# --------------------------------------------------------------------------- resources_corrected


def test_a_resources_corrected_event_is_an_invalid_event(tmp_path: Path) -> None:
    v = village(tmp_path)

    response = post_event(v, {"type": "resources_corrected", "resources": {"gold": 1000}})

    assert response.status_code == 422, response.text
    assert error_code(response) == "invalid_event"


def test_openapi_no_longer_documents_resources_corrected_in(shared: Village) -> None:
    assert "ResourcesCorrectedIn" not in json.dumps(openapi(shared))


# --------------------------------------------------------------------------- runes


def test_item_rule_no_longer_reads_a_rune() -> None:
    from clashpilot.gamedata.pack import load_pack
    from clashpilot.gamedata.rules import item_rule

    pack = load_pack(items_pack())
    assert RUNE in items_pack()["rules"]
    assert item_rule(pack, RUNE) is None
    # The book and potion rules of the same pack are still read.
    assert item_rule(pack, "book_of_building") is not None
    assert item_rule(pack, "builder_potion") is not None


def test_comparing_a_rune_is_unsupported(shared: Village) -> None:
    answer = compare_item(shared, RUNE)

    assert answer["status"] == "unsupported", answer
    assert [o for o in answer["options"] if o["kind"] != "keep"] == [], answer["options"]


def test_using_a_rune_is_an_unsupported_item(tmp_path: Path) -> None:
    v = village(tmp_path)

    response = post_event(v, {"type": "item_used", "item": RUNE, "task_id": None, "at": NOW})

    assert response.status_code == 422, response.text
    assert error_code(response) == "unsupported_item"


# --------------------------------------------------------------------------- task_started payload


def test_a_task_started_row_holds_lane_slot_and_end_only(tmp_path: Path) -> None:
    v = village(tmp_path)
    first = min(
        (a for a in latest(v)["assignments"] if a["status"] == "planned"),
        key=lambda a: (a["start"], a["task_id"]),
    )
    v.clock.now = first["start"]

    response = post_event(
        v, {"type": "task_started", "task_id": first["task_id"], "at": first["start"]}
    )
    assert response.status_code == 200, response.text

    rows = [row for row in journal(v) if row["type"] == "task_started"]
    assert len(rows) == 1, rows
    payload = rows[0]["payload"]
    assert set(payload) == TASK_STARTED_PAYLOAD, payload


# --------------------------------------------------------------------------- gems and helpers


def test_gem_finish_options_give_their_price_and_are_never_refused_for_lack_of_gems(
    shared: Village,
) -> None:
    answer = compare_gems(shared)

    assert answer["status"] == "ok", answer
    assert "not_enough_gems" not in codes(answer["reasons"]), answer["reasons"]
    finishes = {o["task_id"]: o for o in answer["options"] if o["kind"] == "gem_finish"}
    for task_id, end in RUNNING.items():
        price = gems_for(end - NOW)
        assert price is not None, task_id
        assert task_id in finishes, (task_id, answer["options"])
        option = finishes[task_id]
        assert option["gems"] == gems_for(end - option["at"]), option


def test_the_gems_answer_has_no_helpers(shared: Village) -> None:
    assert "helper_upgrade" in items_pack()["rules"]

    answer = compare_gems(shared)

    assert "helpers" not in answer, answer
    assert "HelperOptionOut" not in json.dumps(openapi(shared))


# --------------------------------------------------------------------------- consequences


def test_consequences_carry_no_resource_and_resource_filled_is_gone(shared: Village) -> None:
    answers = [
        compare_item(shared, "book_of_building"),
        compare_item(shared, "builder_potion"),
        compare_item(shared, "research_potion"),
        compare_item(shared, RUNE),
        compare_gems(shared),
    ]
    seen = 0
    for answer in answers:
        for consequence in consequences(answer):
            seen += 1
            assert consequence["code"] != "resource_filled", consequence
            for key in REMOVED_CONSEQUENCE_KEYS:
                assert key not in consequence, consequence
    assert seen > 0
    document = openapi(shared)
    properties = document["components"]["schemas"]["ConsequenceOut"]["properties"]
    for key in REMOVED_CONSEQUENCE_KEYS:
        assert key not in properties, properties
    assert "resource_filled" not in json.dumps(document)


def test_job_shortened_is_unchanged(shared: Village) -> None:
    for answer in (compare_item(shared, "book_of_building"), compare_gems(shared)):
        jobs = [c for c in consequences(answer) if c["code"] == "job_shortened"]
        assert jobs, answer["options"]
        for consequence in jobs:
            assert set(consequence) >= JOB_SHORTENED_KEYS, consequence
            assert isinstance(consequence["message"], str) and consequence["message"]
    gems = compare_gems(shared)
    cannon = next(
        o for o in gems["options"] if o["kind"] == "gem_finish" and o["task_id"] == CANNON_TASK
    )
    moved = shortened(cannon)[CANNON_TASK]
    assert (moved["end_before"], moved["end_after"]) == (CANNON_END, cannon["at"])


# --------------------------------------------------------------------------- books and potions


def test_a_book_still_ends_the_running_cannon_at_once(shared: Village) -> None:
    answer = compare_item(shared, "book_of_building")

    assert answer["status"] == "ok", answer
    option = use_option(answer, CANNON_TASK)
    moved = shortened(option)[CANNON_TASK]
    assert (moved["end_before"], moved["end_after"]) == (CANNON_END, option["at"])
    assert option["finish_delta_s"] == option["at"] - CANNON_END


def test_a_builder_potion_still_speeds_up_the_running_cannon(shared: Village) -> None:
    rule = items_pack()["rules"]["builder_potion"]
    m, d = rule["duration_multiplier"], rule["duration_s"]

    answer = compare_item(shared, "builder_potion")

    assert answer["status"] == "ok", answer
    option = use_option(answer, None)
    at = option["at"]
    assert at == NOW, option
    left = CANNON_END - at
    expected = at + math.ceil(left / m) if left <= d * m else CANNON_END - d * (m - 1)
    moved = shortened(option)
    assert (moved[CANNON_TASK]["end_before"], moved[CANNON_TASK]["end_after"]) == (
        CANNON_END,
        expected,
    )
    assert HERO_TASK not in moved, moved


# --------------------------------------------------------------------------- scenarios


def test_compare_figures_have_no_remaining_cost(shared: Village) -> None:
    created = scenario(shared, "Labo tout de suite", {"type": "start_now", "task_id": LAB_TASK})
    assert created["status"] == "ok", created
    assert "remaining_cost" not in created

    body = ok(
        shared.client.post(
            f"{URL}/scenarios/compare", json={"scenario_ids": [created["scenario_id"]]}
        )
    )

    rows = [body["plan"], *body["scenarios"]]
    assert [row.get("scenario_id") for row in body["scenarios"]] == [created["scenario_id"]]
    for row in rows:
        assert "finished_count" in row, row
        assert "remaining_cost" not in row, row
    schemas = openapi(shared)["components"]["schemas"]
    for name in ("PlanFiguresOut", "ScenarioFiguresOut"):
        assert "remaining_cost" not in schemas[name]["properties"], schemas[name]


def test_start_scenarios_are_never_refused_for_lack_of_funds(shared: Village) -> None:
    plan = latest(shared)
    tasks = sorted({a["task_id"] for a in plan["assignments"] if a["status"] == "planned"})
    assert tasks, plan
    for task_id in tasks:
        for overlay in (
            {"type": "start_now", "task_id": task_id},
            {"type": "start_at", "task_id": task_id, "at": plan["now"]},
        ):
            answer = scenario(shared, f"{overlay['type']} {task_id}", overlay)
            assert "insufficient_funds" not in codes(answer["reasons"]), answer


def test_prerequisite_and_slot_reasons_stay(shared: Village) -> None:
    plan = latest(shared)

    troop = scenario(shared, "Troupe tout de suite", {"type": "start_now", "task_id": TROOP_TASK})
    late = scenario(
        shared,
        "Labo après l'horizon",
        {"type": "start_at", "task_id": LAB_TASK, "at": plan["horizon_end"]},
    )

    assert troop["status"] == "infeasible", troop
    assert codes(troop["reasons"]) == ["missing_prerequisite"], troop
    assert late["status"] == "infeasible", late
    assert codes(late["reasons"]) == ["no_slot"], late
