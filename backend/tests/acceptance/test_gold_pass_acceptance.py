"""Acceptance tests for T16: the gold pass as a strict manual input that shortens durations in the
plan. Frozen with the task.

Guarantees:

- `PUT /api/villages/{id}/manual` accepts `gold_pass: null` (or no key) and `gold_pass:
  {builder_duration_pct, lab_duration_pct, end}` with two integers from 1 to 100 and a strictly
  positive integer `end` (epoch seconds); `GET manual` returns what was stored.
- It answers 422 `invalid_manual_state` for a percentage of 0 or 101, an `end` of 0 or below, an
  unknown key in `gold_pass`, a missing key, and an empty `gold_pass`.
- With `{builder_duration_pct: 80, lab_duration_pct: 100, end: E}` and E after the plan's instant, a
  10 h builder task started before E lasts 8 h in the plan, one started at E or after lasts 10 h,
  a lab research keeps its duration. With `lab_duration_pct: 50` a 10 h research started before E
  lasts 5 h and the builder tasks are untouched.
- It applies to both villages: a plan of the builder base (`base: "builder"`) shortens its `builder`
  and `lab` lanes the same way.
- A gold pass ending before the plan's instant changes no duration; without a gold pass the plans
  are those of before the task.
- A gold pass and a manual event on the same lane and period combine as two manual events already
  do (the rule of `effective_duration`), with no new rule.
- After a `PUT manual` that adds or removes the gold pass, a new `POST plans` takes it into account,
  and a replanning recompiles with the current input.

Readings fixed here:

- The village is built by this file (nothing else pins 10 h tasks): a fictional pack where, in
  each village, a laboratory (it opens the lane `lab`), five buildings of the lane `builder` and
  three troops of the lane `lab` have a second level of exactly 10 h without prerequisite, and an
  export owning every one at level 1.
  One builder per village (typed in the manual input), so the tasks of a lane follow one another.
  The lab of the builder base is the lane `lab` of the pack, as in `fictional_pack_builder_base`.
- "lasts" is `end - start` of a planned assignment (`status` `planned`), with the `rollout` engine
  and the always-available profile of the other acceptance tests; the expectation of a row
  depends on its own `start` against E, so the test never guesses where the engine puts a task.
  Each case first checks that rows of the kind it asserts exist (one before E; for the 80 %
  case, one at or after E too).
- "applies to both villages": gold pass 80 / 50 read on the plans of each `base`, builder rows
  at 8 h and lab rows at 5 h before E.
- "ending before the plan's instant": E = the plan's instant minus one second, the only way to
  state "before" with a strictly positive `end`. "Without a gold pass": the key absent, `null`
  and the expired one give the same assignments, every task at its pack duration of 10 h.
- "combine as two manual events": a gold pass 80 % plus an event of 50 % on `builder` over the
  same period (from the plan's instant to E) lasts 4 h for each task started before E, and the plan
  equals the plan of two manual events (80 % and 50 %) over that period.
- "takes into account": a plan posted after the `PUT` has the reduced durations (and the full ones
  after a `PUT` with `gold_pass: null`); a replanning (`priority_changed` on the latest plan,
  asked after the `PUT`) gives a latest plan with them as well.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from clashpilot.api.app import create_app
from clashpilot.settings import Settings

HOUR = 3600
TEN_H = 10 * HOUR
NOW = 1_795_852_800  # 2026-11-28T08:00:00Z
E = NOW + 20 * HOUR
BASES = ("home", "builder")

PROFILE = {
    "tz": "UTC",
    "weekly": [],
    "exceptions": [],
    "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
}
OBJECTIVE = {
    "value": 1.0,
    "goal": 0.0,
    "idle": 1.0,
    "night": 0.5,
    "logins": 0.2,
    "perturbation": 0.0,
    "preferred": 0.0,
}
KEYS = ("builder_duration_pct", "lab_duration_pct", "end")


# ----------------------------------------------------------------------- the fictional village

HOME = {
    "town_hall": 9500001,
    "hut": 9500002,
    "laboratory": 9500003,
    "buildings": 9500010,
    "troops": 9500020,
}
BUILDER = {
    "town_hall": 9600001,
    "hut": 9600002,
    "laboratory": 9600003,
    "buildings": 9600010,
    "troops": 9600020,
}
BUILDINGS = 5
TROOPS = 3


def _item(data_id: int, name: str, village: str, **extra: Any) -> dict[str, Any]:
    return {"data_id": data_id, "name": name, "village": village, **extra}


def _pack() -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    levels: list[dict[str, Any]] = []

    def level(data_id: int, number: int, duration_s: int) -> None:
        levels.append(
            {
                "data_id": data_id,
                "level": number,
                "duration_s": duration_s,
                "cost": {},
                "requires": [],
                "source": "s1",
            }
        )

    for village, ids in (("home", HOME), ("builder", BUILDER)):
        items.append(
            _item(
                ids["town_hall"],
                f"Hôtel fictif {village}",
                village,
                kind="building",
                lane="builder",
                category="town_hall",
                tags=["town_hall"],
                max_count_by_th={"1": 1},
            )
        )
        items.append(
            _item(
                ids["hut"],
                f"Cabane fictive {village}",
                village,
                kind="building",
                lane="none",
                category="builder_hut",
                tags=["builder_hut"],
                max_count_by_th={"1": 1},
            )
        )
        items.append(
            _item(
                ids["laboratory"],
                f"Laboratoire fictif {village}",
                village,
                kind="building",
                lane="builder",
                category="laboratory",
                tags=["laboratory"],
                max_count_by_th={"1": 1},
            )
        )
        level(ids["town_hall"], 1, 60)
        level(ids["hut"], 1, 60)
        level(ids["laboratory"], 1, 60)
        for index in range(BUILDINGS):
            data_id = ids["buildings"] + index
            items.append(
                _item(
                    data_id,
                    f"Bâtiment fictif {village} {index}",
                    village,
                    kind="building",
                    lane="builder",
                    category="defense",
                    tags=["defense"],
                    max_count_by_th={"1": 1},
                )
            )
            level(data_id, 1, 60)
            level(data_id, 2, TEN_H)
        for index in range(TROOPS):
            data_id = ids["troops"] + index
            items.append(
                _item(
                    data_id,
                    f"Troupe fictive {village} {index}",
                    village,
                    kind="troop",
                    lane="lab",
                    category="troop",
                    tags=[],
                )
            )
            level(data_id, 1, 60)
            level(data_id, 2, TEN_H)
    return {
        "schema_version": 1,
        "pack_id": "fictional-pack-gold-pass",
        "game_version": "test-gold-pass-0",
        "as_of": "2026-01-01",
        "fictional": True,
        "sources": [
            {
                "id": "s1",
                "label": "Source fictive de test",
                "url": "https://example.invalid/fictional-gold-pass-pack",
                "retrieved_at": "2026-01-01",
                "license": "CC0-1.0",
            }
        ],
        "items": items,
        "levels": levels,
        "storage": [],
        "rules": {},
    }


def _export() -> dict[str, Any]:
    def owned(ids: dict[str, int]) -> tuple[list[dict[str, int]], list[dict[str, int]]]:
        buildings = [
            {"data": ids["town_hall"], "lvl": 1},
            {"data": ids["hut"], "lvl": 1},
            {"data": ids["laboratory"], "lvl": 1},
        ]
        buildings += [{"data": ids["buildings"] + i, "lvl": 1} for i in range(BUILDINGS)]
        troops = [{"data": ids["troops"] + i, "lvl": 1} for i in range(TROOPS)]
        return buildings, troops

    buildings, units = owned(HOME)
    buildings2, units2 = owned(BUILDER)
    return {
        "tag": "#FICTIFPASSOR",
        "timestamp": NOW - HOUR,
        "buildings": buildings,
        "units": units,
        "buildings2": buildings2,
        "units2": units2,
    }


# ------------------------------------------------------------------------------------ HTTP helpers


def ok(response: Any, *statuses: int) -> Any:
    assert response.status_code in (statuses or (200,)), response.text
    return response.json()


def api_in(data_dir: Path) -> TestClient:
    data_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(data_dir=data_dir, frontend_dist=data_dir / "no-dist")
    return TestClient(create_app(settings, clock=lambda: NOW))


@pytest.fixture
def village(tmp_path: Path) -> tuple[TestClient, str]:
    api = api_in(tmp_path / "data")
    pack = _pack()
    ok(api.post("/api/gamedata/packs", json=pack), 200, 201)
    ok(api.put(f"/api/gamedata/packs/{pack['pack_id']}/active"))
    found = ok(
        api.post(
            "/api/villages/import",
            content=json.dumps(_export()).encode("utf-8"),
            headers={"content-type": "application/json"},
        ),
        200,
        201,
    )
    village_id: str = found["village_id"]
    ok(api.put(f"/api/villages/{village_id}/schedule", json=PROFILE))
    return api, village_id


def manual(**extra: Any) -> dict[str, Any]:
    return {"builders_total": 1, "builder_base_builders": 1, **extra}


def gold_pass(builder: int = 80, lab: int = 100, end: int = E) -> dict[str, int]:
    return {"builder_duration_pct": builder, "lab_duration_pct": lab, "end": end}


def put_manual(api: TestClient, village_id: str, body: dict[str, Any]) -> Any:
    return api.put(f"/api/villages/{village_id}/manual", json=body)


def event(pct: int, end: int = E) -> dict[str, Any]:
    return {
        "label": "Bonus fictif",
        "start": NOW,
        "end": end,
        "lane": "builder",
        "duration_pct": pct,
    }


def plan(api: TestClient, village_id: str, base: str = "home") -> dict[str, Any]:
    return ok(
        api.post(
            f"/api/villages/{village_id}/plans",
            json={"engine": "rollout", "horizon_days": 30, "base": base},
        ),
        201,
    )


def latest(api: TestClient, village_id: str, base: str = "home") -> dict[str, Any]:
    params = {} if base == "home" else {"base": base}
    return ok(api.get(f"/api/villages/{village_id}/plans/latest", params=params))


def rows(computed: dict[str, Any], lane: str) -> list[dict[str, Any]]:
    return [
        row for row in computed["assignments"] if row["status"] == "planned" and row["lane"] == lane
    ]


def lasted(row: dict[str, Any]) -> int:
    return int(row["end"] - row["start"])


def shape(computed: dict[str, Any]) -> list[tuple[str, str, int, int]]:
    return sorted(
        (row["task_id"], row["lane"], row["start"], row["end"]) for row in computed["assignments"]
    )


def expect_durations(
    computed: dict[str, Any],
    lane: str,
    *,
    before: int,
    after: int | None,
    what: str,
) -> None:
    """Every planned row of `lane` started before E lasts `before`, the others `after`."""
    found = rows(computed, lane)
    early = [row for row in found if row["start"] < E]
    assert early, f"{what}: no {lane} task starts before E"
    assert {lasted(row) for row in early} == {before}, (what, lane, sorted(map(lasted, early)))
    if after is not None:
        late = [row for row in found if row["start"] >= E]
        assert late, f"{what}: no {lane} task starts at or after E"
        assert {lasted(row) for row in late} == {after}, (what, lane, sorted(map(lasted, late)))


def expect_every_duration(computed: dict[str, Any], what: str) -> None:
    for lane in ("builder", "lab"):
        found = rows(computed, lane)
        assert found, f"{what}: no {lane} task planned"
        assert {lasted(row) for row in found} == {TEN_H}, (what, lane, sorted(map(lasted, found)))


# ================================================================================= the stored input


def test_put_manual_accepts_a_gold_pass_and_get_returns_it(village: tuple[TestClient, str]) -> None:
    api, village_id = village
    ok(put_manual(api, village_id, manual(gold_pass=gold_pass(80, 100, E))))
    got = ok(api.get(f"/api/villages/{village_id}/manual"))
    assert got["gold_pass"] == gold_pass(80, 100, E), got


@pytest.mark.parametrize(
    "stored",
    [gold_pass(1, 1, 1), gold_pass(100, 100, E), gold_pass(20, 50, 2_000_000_000)],
    ids=["lowest", "highest", "typical"],
)
def test_put_manual_accepts_the_bounds(
    village: tuple[TestClient, str], stored: dict[str, int]
) -> None:
    api, village_id = village
    ok(put_manual(api, village_id, manual(gold_pass=stored)))
    got = ok(api.get(f"/api/villages/{village_id}/manual"))
    assert got["gold_pass"] == stored, got


def test_get_manual_answers_null_without_a_gold_pass(village: tuple[TestClient, str]) -> None:
    api, village_id = village
    before = ok(api.get(f"/api/villages/{village_id}/manual"))
    assert "gold_pass" in before and before["gold_pass"] is None, before

    ok(put_manual(api, village_id, manual()))  # no key at all
    absent = ok(api.get(f"/api/villages/{village_id}/manual"))
    assert "gold_pass" in absent and absent["gold_pass"] is None, absent

    ok(put_manual(api, village_id, manual(gold_pass=gold_pass())))
    ok(put_manual(api, village_id, manual(gold_pass=None)))
    removed = ok(api.get(f"/api/villages/{village_id}/manual"))
    assert "gold_pass" in removed and removed["gold_pass"] is None, removed


def with_pass(**change: Any) -> dict[str, Any]:
    return {**gold_pass(), **change}


def without(key: str) -> dict[str, Any]:
    return {name: value for name, value in gold_pass().items() if name != key}


REFUSED: dict[str, Any] = {
    "builder_pct_0": with_pass(builder_duration_pct=0),
    "builder_pct_101": with_pass(builder_duration_pct=101),
    "lab_pct_0": with_pass(lab_duration_pct=0),
    "lab_pct_101": with_pass(lab_duration_pct=101),
    "end_0": with_pass(end=0),
    "end_negative": with_pass(end=-1),
    "unknown_key": with_pass(season="x"),
    "missing_builder_pct": without("builder_duration_pct"),
    "missing_lab_pct": without("lab_duration_pct"),
    "missing_end": without("end"),
    "empty": {},
}


@pytest.mark.parametrize("name", sorted(REFUSED))
def test_put_manual_refuses_an_invalid_gold_pass(
    village: tuple[TestClient, str], name: str
) -> None:
    api, village_id = village
    # The refusal only means something once a valid gold pass is the one that gets in.
    ok(put_manual(api, village_id, manual(gold_pass=gold_pass())))

    refused = put_manual(api, village_id, manual(gold_pass=REFUSED[name]))
    assert refused.status_code == 422, (name, refused.text)
    assert refused.json()["detail"]["code"] == "invalid_manual_state", refused.text


# ======================================================================= durations in the plans


@pytest.mark.parametrize("base", BASES)
def test_builder_reduction_shortens_builder_tasks_started_before_the_end(
    village: tuple[TestClient, str], base: str
) -> None:
    api, village_id = village
    ok(put_manual(api, village_id, manual(gold_pass=gold_pass(80, 100, E))))
    computed = plan(api, village_id, base)

    expect_durations(computed, "builder", before=8 * HOUR, after=TEN_H, what=f"80 % ({base})")
    expect_durations(computed, "lab", before=TEN_H, after=None, what=f"lab at 100 % ({base})")
    assert {lasted(row) for row in rows(computed, "lab")} == {TEN_H}


@pytest.mark.parametrize("base", BASES)
def test_lab_reduction_shortens_research_started_before_the_end(
    village: tuple[TestClient, str], base: str
) -> None:
    api, village_id = village
    ok(put_manual(api, village_id, manual(gold_pass=gold_pass(100, 50, E))))
    computed = plan(api, village_id, base)

    expect_durations(computed, "lab", before=5 * HOUR, after=None, what=f"lab 50 % ({base})")
    assert {lasted(row) for row in rows(computed, "builder")} == {TEN_H}, base


@pytest.mark.parametrize("base", BASES)
def test_the_gold_pass_applies_to_both_villages(village: tuple[TestClient, str], base: str) -> None:
    api, village_id = village
    ok(put_manual(api, village_id, manual(gold_pass=gold_pass(80, 50, E))))
    computed = plan(api, village_id, base)

    expect_durations(computed, "builder", before=8 * HOUR, after=None, what=f"builder ({base})")
    expect_durations(computed, "lab", before=5 * HOUR, after=None, what=f"lab ({base})")


def test_a_gold_pass_ended_before_the_plan_changes_nothing(
    village: tuple[TestClient, str],
) -> None:
    api, village_id = village
    ok(put_manual(api, village_id, manual()))
    plain = {base: plan(api, village_id, base) for base in BASES}

    ok(put_manual(api, village_id, manual(gold_pass=None)))
    null = {base: plan(api, village_id, base) for base in BASES}

    ok(put_manual(api, village_id, manual(gold_pass=gold_pass(10, 10, NOW - 1))))
    expired = {base: plan(api, village_id, base) for base in BASES}

    for base in BASES:
        expect_every_duration(plain[base], f"no gold pass ({base})")
        assert shape(null[base]) == shape(plain[base]), base
        assert shape(expired[base]) == shape(plain[base]), base
        expect_every_duration(expired[base], f"ended gold pass ({base})")


# ================================================================== with a manual event, replanning


def test_a_gold_pass_and_an_event_combine_like_two_events(
    village: tuple[TestClient, str],
) -> None:
    api, village_id = village
    ok(put_manual(api, village_id, manual(gold_pass=gold_pass(80, 100, E), events=[event(50)])))
    combined = plan(api, village_id)
    expect_durations(combined, "builder", before=4 * HOUR, after=None, what="gold pass + event")
    assert {lasted(row) for row in rows(combined, "lab")} == {TEN_H}

    ok(put_manual(api, village_id, manual(events=[event(80), event(50)])))
    two_events = plan(api, village_id)
    assert shape(combined) == shape(two_events)


def test_a_new_plan_follows_the_gold_pass_added_then_removed(
    village: tuple[TestClient, str],
) -> None:
    api, village_id = village
    ok(put_manual(api, village_id, manual()))
    first = plan(api, village_id)
    expect_every_duration(first, "before the gold pass")

    ok(put_manual(api, village_id, manual(gold_pass=gold_pass(80, 50, E))))
    added = plan(api, village_id)
    expect_durations(added, "builder", before=8 * HOUR, after=TEN_H, what="gold pass added")
    expect_durations(added, "lab", before=5 * HOUR, after=None, what="gold pass added")

    ok(put_manual(api, village_id, manual(gold_pass=None)))
    removed = plan(api, village_id)
    expect_every_duration(removed, "gold pass removed")
    assert shape(removed) == shape(first)


def replan(api: TestClient, village_id: str) -> dict[str, Any]:
    previous = latest(api, village_id)
    ok(
        api.post(
            f"/api/villages/{village_id}/plans/{previous['plan_id']}/events",
            json={"type": "priority_changed", "objective": OBJECTIVE},
        )
    )
    current = latest(api, village_id)
    assert current["plan_id"] != previous["plan_id"]
    return current


def test_a_replanning_recompiles_with_the_current_gold_pass(
    village: tuple[TestClient, str],
) -> None:
    api, village_id = village
    ok(put_manual(api, village_id, manual()))
    plan(api, village_id)

    ok(put_manual(api, village_id, manual(gold_pass=gold_pass(80, 50, E))))
    added = replan(api, village_id)
    expect_durations(added, "builder", before=8 * HOUR, after=TEN_H, what="replanned with it")
    expect_durations(added, "lab", before=5 * HOUR, after=None, what="replanned with it")

    ok(put_manual(api, village_id, manual(gold_pass=None)))
    removed = replan(api, village_id)
    expect_every_duration(removed, "replanned without it")
