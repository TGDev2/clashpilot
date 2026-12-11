"""Acceptance tests for T06: no farm mode any more, the plan reads no resource. Frozen with the
task.

Guarantees:

- On a new database, for the home village as for the builder base: an active pack, an export,
  `PUT manual` with the number of builders alone and a schedule are enough for `POST
  /api/villages/{id}/plans` to answer 201, with every registered engine.
- No 409 `missing_input` answer names a resource: `detail.missing` only holds `schedule_profile`
  or `builders_total`.
- `/openapi.json` holds neither `farm_mode`, `farm_targets`, `FarmTargetsOut`, `FarmPaymentOut`,
  nor a property `costs` or `cost` in `PlanOut` and `ActionOut`.
- `PUT /api/villages/{id}/preferences` with `farm_mode` answers 422; the other preference keys
  (`strategy`, `composition`, `critical_path`, `town_hall_skip_lanes`, `composition_first`,
  `war_auto`, `war_windows`) work as before.
- `GET .../recommendations/now` carries no `farm_targets` and no `cost` on its actions; the
  `start`, `overdue` and `wait` actions keep their other keys.
- A plan never carries the warning `no_farm_rate`, and no reliability factor is
  `estimated_resource`, `stale_resource` or `aging_resource`.
- `GET .../critical-path`, `POST .../town-hall/compare`, `POST .../scenarios` and `POST
  .../items/compare` answer without error on a village without any resource input.
- The module `clashpilot.planning.farm` can no longer be imported, and `compile_problem` no
  longer takes the argument `farm_mode` (TypeError).

Readings fixed here:

- The fictional packs used (`fictional_pack_critical.json`, `fictional_pack_builder_base.json`)
  price their levels in gold, elixir, dark elixir, builder gold and builder elixir: the plans
  below consume resources, and no test types a stock, an income, a storage cap or any other
  resource key (SPEC 6). The manual input holds the number of builders and nothing else.
- "every registered engine": one test per name of `PLANNERS`, the registry `GET
  /api/meta/engines` lists, with the solver budget of SPEC 7 (`planner_overrides`). No plan is
  pinned: each engine only has to give a plan.
- "answer without error": a 2xx status (`POST .../scenarios` answers 201, the others 200).
- "works as before" for the preferences: a `PUT` of those keys answers 200, `GET` gives the
  document back as stored (the answer-only key `detected_war_windows` aside), and `POST plans`
  with an empty body echoes the stored plan keys; `war_auto` without a token still warns
  `war_detection_unavailable` (E39).
- The keys an action keeps: those it carried before this task, `cost` excepted. The actions are
  read at the second before the plan's second start instant, so the starts planned at the plan's
  `now` are overdue, the player waits, and the next starts follow.
- The reliability factors read are those of the `recommendations/now` actions and of the item
  advisor options, the two places the API shows them.
"""

from __future__ import annotations

import dataclasses
import importlib
import importlib.util
import inspect
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import clashpilot.planning  # noqa: F401  (registers the engines)
from clashpilot.api.app import create_app
from clashpilot.planning.registry import PLANNERS
from clashpilot.settings import Settings

HOUR = 3600
DAY = 24 * HOUR

BACKEND = Path(__file__).resolve().parents[2]
FIXTURES = BACKEND / "tests" / "fixtures"

# SPEC 7: the solver budget of the tests that run `cpsat` or `auto` through the API.
OVERRIDES = {"max_rollouts": 200, "solver_window_days": 3, "solver_max_deterministic_time": 3.0}

RESOURCE_FACTORS = {"estimated_resource", "stale_resource", "aging_resource"}
ALLOWED_MISSING = {"schedule_profile", "builders_total"}
REMOVED_NAMES = ("farm_mode", "farm_targets", "FarmTargetsOut", "FarmPaymentOut")

# Every key an action carried before this task, `cost` aside (E25, E37).
ACTION_KEYS = {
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
    "overdue_since",
}

PROFILE = {
    "tz": "UTC",
    "weekly": [],
    "exceptions": [],
    "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
}


@dataclasses.dataclass(frozen=True)
class Fixture:
    """A fictional pack and export, the base to plan and the builder count typed for it."""

    pack: Path
    export: Path
    village: str
    now: int
    base: str
    manual: Mapping[str, int]


HOME = Fixture(
    pack=FIXTURES / "packs" / "fictional_pack_critical.json",
    export=FIXTURES / "exports" / "fictional_export_critical.json",
    village="FICTIFCRIT",
    now=1_795_766_400,  # 2026-11-27T08:00:00Z, the export is one hour older
    base="home",
    manual={"builders_total": 5},
)
BUILDER = Fixture(
    pack=FIXTURES / "packs" / "fictional_pack_builder_base.json",
    export=FIXTURES / "exports" / "fictional_export_builder_base.json",
    village="FICTIFOUVR",
    now=1_795_852_800,  # 2026-11-28T08:00:00Z, the export is one hour older
    base="builder",
    manual={"builder_base_builders": 3},  # the export runs three builder jobs
)
BASES = {"home": HOME, "builder": BUILDER}

COMPOSITION = [9200007]  # a laboratory troop of the critical pack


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
    fixture: Fixture

    @property
    def path(self) -> str:
        return f"/api/villages/{self.fixture.village}"

    def query(self) -> dict[str, str]:
        return {"base": "builder"} if self.fixture.base == "builder" else {}

    def plan_body(self, body: Mapping[str, Any]) -> dict[str, Any]:
        extra = {"base": "builder"} if self.fixture.base == "builder" else {}
        return {**body, **extra}


def ok(response: Any, *codes: int) -> Any:
    assert response.status_code in (codes or (200,)), response.text
    return response.json()


def village(
    tmp_path: Path, fixture: Fixture, *, schedule: bool = True, manual: bool = True
) -> Village:
    """A new database with the fixture's pack (active) and export, then the schedule and the
    builder count unless left out."""
    clock = Clock(fixture.now)
    settings = Settings(
        data_dir=tmp_path,
        frontend_dist=tmp_path / "no-dist",
        planner_overrides=dict(OVERRIDES),
    )
    v = Village(TestClient(create_app(settings, clock=clock)), clock, fixture)
    pack: dict[str, Any] = json.loads(fixture.pack.read_text(encoding="utf-8"))
    ok(v.client.post("/api/gamedata/packs", json=pack), 200, 201)
    ok(v.client.put(f"/api/gamedata/packs/{pack['pack_id']}/active"))
    export: dict[str, Any] = json.loads(fixture.export.read_text(encoding="utf-8"))
    export["timestamp"] = fixture.now - HOUR
    ok(
        v.client.post(
            "/api/villages/import",
            content=json.dumps(export).encode("utf-8"),
            headers={"content-type": "application/json"},
        ),
        200,
        201,
    )
    if schedule:
        ok(v.client.put(f"{v.path}/schedule", json=PROFILE))
    if manual:
        ok(v.client.put(f"{v.path}/manual", json=dict(fixture.manual)))
    return v


def post_plan(v: Village, body: Mapping[str, Any] | None = None) -> dict[str, Any]:
    payload = v.plan_body(body if body is not None else {"engine": "rollout", "profile": "repro"})
    plan: dict[str, Any] = ok(v.client.post(f"{v.path}/plans", json=payload), 201)
    return plan


def factor_codes(reliability: Mapping[str, Any]) -> set[str]:
    return {factor["code"] for factor in reliability["factors"]}


# =========================================== 1. builders and schedule are enough, every engine


@pytest.mark.parametrize("engine", sorted(PLANNERS))
@pytest.mark.parametrize("base", sorted(BASES))
def test_builders_and_a_schedule_are_enough_to_plan_with_every_engine(
    tmp_path: Path, base: str, engine: str
) -> None:
    v = village(tmp_path, BASES[base])
    engines = ok(v.client.get("/api/meta/engines"))
    assert engine in json.dumps(engines)  # the registry the API lists

    answer = v.client.post(
        f"{v.path}/plans", json=v.plan_body({"engine": engine, "profile": "repro"})
    )

    assert answer.status_code == 201, (
        f"POST plans ({base}, {engine}) with builders and schedule only: {answer.text}"
    )
    plan = answer.json()
    assert plan["engine"] == engine
    latest = ok(v.client.get(f"{v.path}/plans/latest", params=v.query()))
    assert latest["plan_id"] == plan["plan_id"]


# =========================================== 2. missing_input names no resource


@pytest.mark.parametrize("base", sorted(BASES))
def test_missing_input_only_names_the_schedule_or_the_builders(tmp_path: Path, base: str) -> None:
    v = village(tmp_path, BASES[base], schedule=False, manual=False)

    answers = {
        "POST plans": v.client.post(f"{v.path}/plans", json=v.plan_body({"engine": "rollout"})),
        "GET critical-path": v.client.get(f"{v.path}/critical-path", params=v.query()),
    }

    for route, answer in answers.items():
        assert answer.status_code == 409, f"{route}: {answer.text}"
        detail = answer.json()["detail"]
        assert detail["code"] == "missing_input", f"{route}: {detail}"
        missing = set(detail["missing"])
        assert "schedule_profile" in missing, f"{route}: {detail}"
        assert missing <= ALLOWED_MISSING, f"{route} names more than the schedule: {detail}"


# =========================================== 3. OpenAPI


def test_openapi_holds_no_farm_mode_nor_any_cost_of_a_plan_or_an_action(tmp_path: Path) -> None:
    document = ok(TestClient(create_app(Settings(data_dir=tmp_path))).get("/openapi.json"))
    schemas = document["components"]["schemas"]
    text = json.dumps(document)

    assert "/api/villages/{village_id}/preferences" in document["paths"]  # the document is whole
    for name in REMOVED_NAMES:
        assert name not in text, f"/openapi.json still spells {name}"
    for schema in ("PlanOut", "ActionOut"):
        properties = set(schemas[schema]["properties"])
        assert {"cost", "costs"}.isdisjoint(properties), f"{schema}: {sorted(properties)}"


# =========================================== 4. preferences


@pytest.mark.parametrize("mode", ["tracked", "on_demand"])
@pytest.mark.parametrize("base", sorted(BASES))
def test_putting_a_farm_mode_preference_answers_422(tmp_path: Path, base: str, mode: str) -> None:
    v = village(tmp_path, BASES[base])

    answer = v.client.put(f"{v.path}/preferences", params=v.query(), json={"farm_mode": mode})

    assert answer.status_code == 422, f"PUT preferences farm_mode={mode}: {answer.text}"
    assert ok(v.client.get(f"{v.path}/preferences", params=v.query())) == {}


def test_the_other_preference_keys_work_as_before(tmp_path: Path) -> None:
    v = village(tmp_path, HOME)
    document = {
        "strategy": "defense",
        "composition": COMPOSITION,
        "critical_path": True,
        "town_hall_skip_lanes": ["lab"],
        "composition_first": True,
        "war_auto": True,
        "war_windows": [{"start": HOME.now + DAY, "end": HOME.now + DAY + 2 * HOUR}],
    }

    ok(v.client.put(f"{v.path}/preferences", json=document))
    read = ok(v.client.get(f"{v.path}/preferences"))
    read.pop("detected_war_windows", None)
    assert read == document

    plan = post_plan(v, {})
    assert plan["strategy"] == "defense"
    assert plan["composition"] == COMPOSITION
    assert plan["critical_path"] is True
    assert plan["town_hall_skip_lanes"] == ["lab"]
    assert plan["composition_first"] is True
    assert "war_detection_unavailable" in plan["warnings"]


# =========================================== 5. recommendations/now


def test_the_actions_carry_no_cost_and_the_answer_no_farm_targets(tmp_path: Path) -> None:
    v = village(tmp_path, HOME)
    plan = post_plan(v)
    starts = sorted({a["start"] for a in plan["assignments"] if a["status"] == "planned"})
    assert len(starts) >= 2 and starts[0] == plan["now"], starts
    assert starts[1] > plan["now"] + 1, starts
    v.clock.now = starts[1] - 1

    body = ok(v.client.get(f"{v.path}/recommendations/now"))

    assert "farm_targets" not in body, sorted(body)
    kinds = {action["action"] for action in body["actions"]}
    assert {"overdue", "wait", "start"} <= kinds, kinds
    for action in body["actions"]:
        keys = set(action)
        assert "cost" not in keys, action
        assert keys >= ACTION_KEYS, sorted(ACTION_KEYS - keys)


# =========================================== 6. warnings and reliability


@pytest.mark.parametrize("base", sorted(BASES))
def test_no_plan_warns_no_farm_rate_nor_rates_a_resource(tmp_path: Path, base: str) -> None:
    v = village(tmp_path, BASES[base])

    plan = post_plan(v)

    assert "no_farm_rate" not in plan["warnings"], plan["warnings"]
    latest = ok(v.client.get(f"{v.path}/plans/latest", params=v.query()))
    assert "no_farm_rate" not in latest["warnings"], latest["warnings"]
    body = ok(v.client.get(f"{v.path}/recommendations/now", params=v.query()))
    assert body["actions"]
    for action in body["actions"]:
        assert factor_codes(action["reliability"]).isdisjoint(RESOURCE_FACTORS), action


# =========================================== 7. the other planning routes


def test_the_planning_routes_answer_without_any_resource_input(tmp_path: Path) -> None:
    v = village(tmp_path, HOME)
    engine = {"engine": "rollout", "profile": "repro"}
    post_plan(v, engine)

    answers = {
        "GET critical-path": v.client.get(f"{v.path}/critical-path"),
        "POST town-hall/compare": v.client.post(f"{v.path}/town-hall/compare", json=engine),
        "POST scenarios": v.client.post(
            f"{v.path}/scenarios",
            json={
                "name": "Moins de connexions",
                "overlays": [{"type": "reduce_play", "max_logins_per_day": 2}],
                **engine,
            },
        ),
        "POST items/compare": v.client.post(
            f"{v.path}/items/compare", json={"item": "builder_potion", **engine}
        ),
    }

    for route, answer in answers.items():
        assert 200 <= answer.status_code < 300, f"{route}: {answer.status_code} {answer.text}"
    for option in answers["POST items/compare"].json()["options"]:
        assert factor_codes(option["reliability"]).isdisjoint(RESOURCE_FACTORS), option


# =========================================== 8. code


def test_the_farm_module_can_no_longer_be_imported() -> None:
    name = "clashpilot.planning.farm"
    assert importlib.util.find_spec(name) is None, f"{name} still exists"
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(name)


def test_compile_problem_refuses_the_farm_mode_argument() -> None:
    from clashpilot.planning.compile import compile_problem

    assert "farm_mode" not in inspect.signature(compile_problem).parameters, (
        "compile_problem still takes a `farm_mode` argument"
    )
    # The call is refused when its arguments are bound, before any input is read.
    with pytest.raises(TypeError, match="farm_mode"):
        compile_problem(  # type: ignore[call-arg]
            object(),  # type: ignore[arg-type]
            object(),  # type: ignore[arg-type]
            object(),  # type: ignore[arg-type]
            None,
            now=HOME.now,
            horizon_days=90,
            farm_mode="tracked",
        )
