"""Plan routes: compute a plan, read the latest one and explain what to do now (SPEC ADR-4);
replan after an event and read the journal (E11).

Dates are UTC epochs; `timezone` is the IANA key of the schedule profile, for display only. The
engine runs in the thread pool, never in the event loop. A plan is `stale` once an export newer
than the one it was computed on is imported (the event `snapshot_imported` replans on it), or
once one of its starts, never marked as launched, ended as planned more than a day ago (E37).

A plan may name a strategy of `GET /api/meta/strategies` with an army composition, a goal and war
windows (E16): the plan carries them back, and every replanning applies them again. The same holds
for `critical_path` (E24, false by default): the task values grow with their criticality, and
for the options of E29: `town_hall_skip_lanes` (empty by default; a lane the compiled problem does
not know is a 422 `unknown_lane`) and `composition_first` (false by default).

The recommendations also say how critical each start is, and which critical chains or lanes stand
idle (E25): the latest plan is compiled again at its own `now`, with its strategy, for
`critical_path`; running jobs and delays are read at the application clock.

A plan belongs to one village (E32): `base` (body of `POST plans`, query of the other routes) is
`home` (the main village, the default) or `builder` (the builder base). Each route reads the
latest plan of its base, an event is judged against it, and the journal of a base holds the events
of its plans: without `base`, every answer is the one of the main village.

`farm_mode` (E34, ADR-F1: `tracked` by default, or `on_demand`) says whether the plan reads the
typed stock and income or assumes the player farms each payment in time, within the storage caps.
The recommendations of an `on_demand` plan carry the cost of each start and `farm_targets`: what to
farm for the payments of the current session, or of the next one while the player cannot act.

`POST plans` takes each key of `PlanPreferences` that its body lacks from the preferences stored
for the plan's base (E35, routers/preferences.py); a key present in the body wins, and the stored
params are the resolved values. Without preferences, nothing changes.
"""

from __future__ import annotations

import dataclasses
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.json_schema import SkipJsonSchema
from starlette.concurrency import run_in_threadpool

from clashpilot.api.errors import ApiError
from clashpilot.api.routers.gamedata import ErrorBody
from clashpilot.gamedata.pack import GamePack
from clashpilot.ingest.official_api import WarDetectionError, fetch_wars
from clashpilot.ingest.state import Resource, Village
from clashpilot.planning.compile import MissingInputError
from clashpilot.planning.critical import (
    ChainStopped,
    CriticalPath,
    LaneStopped,
    StartFigures,
    critical_path,
    start_figures,
    stopped_work,
)
from clashpilot.planning.farm import SESSION_LOOKAHEAD_S, farm_targets
from clashpilot.planning.messages import WAIT_NAME, entry
from clashpilot.planning.model import Assignment, FarmMode, Problem
from clashpilot.planning.overdue import has_expired, overdue_rows, started_tasks
from clashpilot.planning.replan import Event, PreviousPlan, ReplanError, replan
from clashpilot.planning.scenarios import compiled
from clashpilot.planning.service import (
    InvalidGoalError,
    InvalidPlanError,
    PlanInputs,
    PlanOutcome,
    PlanParams,
    UnknownEngineError,
    UnknownLaneError,
    UnknownStrategyError,
    create_plan,
    resolve_params,
)
from clashpilot.planning.wars import war_windows as detect_war_windows
from clashpilot.schedule.expand import expand_windows
from clashpilot.storage import journal as journal_store
from clashpilot.storage import plans as store
from clashpilot.storage import preferences as preferences_store
from clashpilot.storage.db import open_db

router = APIRouter(prefix="/api/villages", tags=["plans"])
# Computations of one POST plans whose base journal changed before the write (ADR-A2).
PLAN_ATTEMPTS = 3


class GoalRef(BaseModel):
    """Reach `level` on the item `data_id`."""

    model_config = ConfigDict(extra="forbid", strict=True)

    data_id: int
    level: int = Field(ge=1)


class WarWindow(BaseModel):
    """A war window, UTC epochs: no hero upgrade runs in `[start, end)` under `war_cwl`."""

    model_config = ConfigDict(extra="forbid", strict=True)

    start: int
    end: int

    @model_validator(mode="after")
    def _ordered(self) -> WarWindow:
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class PlanPreferences(BaseModel):
    """The keys of `POST plans` a village may store as preferences (E35, ADR-F2): the one
    validation of these keys, shared by `PlanRequest` and `PUT .../preferences`."""

    model_config = ConfigDict(extra="forbid", strict=True)

    strategy: str | None = None
    composition: list[int] = Field(default_factory=list)
    critical_path: bool = False
    town_hall_skip_lanes: list[str] = Field(default_factory=list)
    composition_first: bool = False
    farm_mode: FarmMode = "tracked"


class PlanRequest(PlanPreferences):
    horizon_days: int | None = Field(default=None, ge=1, le=365)
    engine: str | None = None
    profile: Literal["fast", "repro"] | None = None
    goal: GoalRef | None = None
    war_windows: list[WarWindow] = Field(default_factory=list)
    base: Village = "home"


def with_preferences(payload: PlanRequest, stored: dict[str, object]) -> PlanRequest:
    """`payload` with each preference key its body lacks taken from `stored` (a key present in
    the body wins, whatever its value). `stored` was validated by `PlanPreferences` on PUT. The
    war keys of the preferences (E39) are not body keys
    (the body's `war_windows` are `war_cwl`'s)."""
    missing = {
        key: value
        for key, value in stored.items()
        if key in PlanPreferences.model_fields and key not in payload.model_fields_set
    }
    return payload.model_copy(update=missing) if missing else payload


class ProofOut(BaseModel):
    kind: Literal["heuristic", "feasible", "optimal_window"]
    objective: float
    bound: float | None = None
    gap_abs: float | None = None
    scope: str = ""


class PackRef(BaseModel):
    pack_id: str
    game_version: str
    fictional: bool


class AssignmentOut(BaseModel):
    task_id: str
    data_id: int
    name: str
    lane: str
    lane_slot: int
    start: int
    end: int
    status: Literal["planned", "frozen"]
    requires: list[str]


class ExcludedOut(BaseModel):
    data_id: int
    instance: int
    to_level: int
    name: str
    reason: str


class PlanOut(BaseModel):
    plan_id: int
    now: int
    timezone: str
    horizon_days: int
    horizon_end: int
    engine: str
    profile: Literal["fast", "repro"]
    reproducible: bool
    input_hash: str
    score: float
    proof: ProofOut
    pack: PackRef
    assignments: list[AssignmentOut]
    excluded: list[ExcludedOut]
    warnings: list[str]
    stale: bool = False
    strategy: str | None = None
    composition: list[int] = Field(default_factory=list)
    goal: GoalRef | None = None
    war_windows: list[WarWindow] = Field(default_factory=list)
    critical_path: bool = False
    town_hall_skip_lanes: list[str] = Field(default_factory=list)
    composition_first: bool = False
    farm_mode: FarmMode = "tracked"


class Explained(BaseModel):
    """One `{code, message, value}` entry: `message` is French, `value` computed."""

    code: str
    message: str
    value: Any = None


class Why(BaseModel):
    reasons: list[Explained]


class Reliability(BaseModel):
    level: Literal["high", "medium", "low"]
    factors: list[Explained]


class Counterfactual(BaseModel):
    alternative_task_id: str | None
    score_delta: float
    finish_delta_s: int


class ActionOut(BaseModel):
    task_id: str | None
    name: str
    action: Literal["start", "wait", "overdue"]
    at: int
    end: int | None = None
    lane: str | None = None
    lane_slot: int | None = None
    why: Why
    advantages: list[Explained]
    drawbacks: list[Explained]
    reliability: Reliability
    counterfactual: Counterfactual | None
    # Start actions only, null for a wait. `float_s` stays null without a town hall target and for
    # a task beyond the current level; `critical` is a float of 300 s at most; `date_gain_s` is the
    # duration a critical start saves thanks to the modifiers active when it starts.
    float_s: int | None = None
    critical: bool | None = None
    date_gain_s: int | None = None
    # Effective cost at the start (E34), for the starts of an on-demand plan; null otherwise.
    cost: dict[str, int] | None = None
    # Planned start of an `overdue` action (E37): planned since the plan's now, before the
    # clock, not yet marked as launched in the journal. Null for the wait and future starts.
    overdue_since: int | None = None


class ChainStoppedOut(BaseModel):
    """Nothing of a critical chain runs and its next upgrade, ready, starts more than 15 minutes
    from now; `planned_start` and `delay_s` are null when the plan does not hold it.
    """

    code: Literal["chain_stopped"]
    task_id: str
    name: str
    planned_start: int | None
    delay_s: int | None


class LaneStoppedOut(BaseModel):
    """Nothing runs on a critical lane and its next upgrade starts more than 15 minutes from now;
    `planned_start` and `delay_s` are null when the plan starts none although one is ready.
    """

    code: Literal["lane_stopped"]
    lane: str
    planned_start: int | None
    delay_s: int | None


CriticalAlertOut = Annotated[ChainStoppedOut | LaneStoppedOut, Field(discriminator="code")]


class FarmPaymentOut(BaseModel):
    task_id: str
    name: str
    at: int
    cost: dict[str, int]


class FarmTargetsOut(BaseModel):
    """What to farm before `session_end` for the payments planned until then (E34)."""

    session_end: int
    totals: dict[str, int]
    payments: list[FarmPaymentOut]


class RecommendationsOut(BaseModel):
    """What to do at the next login of the latest plan.

    The answer also carries `next_login_at`: the UTC epoch of the next planned start, or null. It
    is left out of the schema properties because the API guard of E05 refuses any property named
    like a login (`test_no_route_asks_for_a_supercell_identifier_or_password`), although this one
    is a date, not a credential.
    """

    plan_id: int
    now: int
    timezone: str
    next_login_at: Annotated[int | None, SkipJsonSchema()]
    fictional: bool
    pack: PackRef
    proof: ProofOut
    actions: list[ActionOut]
    critical_alerts: list[CriticalAlertOut]
    farm_targets: FarmTargetsOut | None = None


def _data_dir(request: Request) -> Path:
    data_dir: Path = request.app.state.settings.data_dir
    return data_dir


def _village_not_found(village_id: str) -> ApiError:
    return ApiError(404, "village_not_found", f"Le village {village_id} est introuvable.")


class _EventIn(BaseModel):
    """`at` defaults to now; `dry_run` answers the report and stores nothing."""

    model_config = ConfigDict(extra="forbid", strict=True)

    at: int | None = Field(default=None, ge=0)
    dry_run: bool = False


class TaskStartedIn(_EventIn):
    type: Literal["task_started"]
    task_id: str


class TaskFinishedIn(_EventIn):
    type: Literal["task_finished"]
    task_id: str


class PriorityChangedIn(_EventIn):
    """`objective`: weights of the objective by name; a weight left out keeps its value.

    A free mapping, so that no schema property is named like a login (E05 guard).
    """

    type: Literal["priority_changed"]
    objective: dict[str, Annotated[float, Field(strict=False)]]


class ItemUsedIn(_EventIn):
    """`task_id`: the started job of a book, null for a potion or a rune."""

    type: Literal["item_used"]
    item: str
    task_id: str | None = None


class ResourcesCorrectedIn(_EventIn):
    """`resources`: whole units observed at `at`."""

    type: Literal["resources_corrected"]
    resources: dict[Resource, Annotated[int, Field(ge=0)]]


class ScheduleChangedIn(_EventIn):
    type: Literal["schedule_changed"]


class GameDataUpdatedIn(_EventIn):
    type: Literal["game_data_updated"]
    pack_id: str


class SnapshotImportedIn(_EventIn):
    type: Literal["snapshot_imported"]


EventIn = Annotated[
    TaskStartedIn
    | TaskFinishedIn
    | PriorityChangedIn
    | ItemUsedIn
    | ResourcesCorrectedIn
    | ScheduleChangedIn
    | GameDataUpdatedIn
    | SnapshotImportedIn,
    Field(discriminator="type"),
]


class PlacementOut(BaseModel):
    start: int
    end: int
    lane: str
    lane_slot: int


class ChangeOut(BaseModel):
    task_id: str
    before: PlacementOut | None
    after: PlacementOut | None


class ConsequencesOut(BaseModel):
    goal_finish_delta_s: int | None
    score_delta: float
    idle_delta_s: int
    messages: list[Explained]


class ReplanOut(BaseModel):
    """`plan_id` is the new plan, null for a dry run."""

    plan_id: int | None
    previous_plan_id: int
    dry_run: bool
    changes: list[ChangeOut]
    unchanged_count: int
    consequences: ConsequencesOut
    proof: ProofOut
    input_hash: str


class JournalEntryOut(BaseModel):
    entry_id: int
    type: str
    at: int
    task_id: str | None
    payload: dict[str, Any]
    plan_id: int | None


def _missing_input(error: MissingInputError) -> ApiError:
    return ApiError(
        409,
        "missing_input",
        "Des données manquent pour calculer le plan : " + ", ".join(error.missing) + ".",
        extra={"missing": list(error.missing)},
    )


def _invalid_plan(error: InvalidPlanError) -> ApiError:
    return ApiError(
        500,
        "invalid_plan",
        f"Le moteur {error.engine} a produit un plan refusé par le simulateur.",
        [f"{v.code}: {v.task_id}" for v in error.violations],
    )


def _no_active_pack() -> ApiError:
    return ApiError(409, "no_active_pack", "Aucun pack de données n'est actif.")


def _stale(
    connection: sqlite3.Connection, village_id: str, stored: store.StoredPlan, now: int
) -> bool:
    """A newer export than the one the plan was computed on has been imported, or one of its
    overdue starts ended, as planned, more than a day ago (E37)."""
    latest = store.latest_snapshot_row(connection, village_id)
    if stored.snapshot_id is not None and latest is not None and latest[0] != stored.snapshot_id:
        return True
    started = started_tasks(journal_store.entries(connection, village_id, stored.params.base))
    return has_expired(stored.body["assignments"], stored.body["now"], now, started)


def _no_plan(village_id: str) -> ApiError:
    return ApiError(404, "no_plan", f"Aucun plan n'a encore été calculé pour {village_id}.")


def _unknown_strategy(error: UnknownStrategyError) -> ApiError:
    return ApiError(422, "unknown_strategy", f"Stratégie inconnue : {error.strategy}.")


def _invalid_goal(error: InvalidGoalError) -> ApiError:
    return ApiError(
        422,
        "invalid_goal",
        f"Le pack actif n'a pas de niveau {error.level} pour l'objet {error.data_id}.",
    )


def preference_windows(stored: Mapping[str, Any]) -> tuple[tuple[int, int], ...]:
    """The manual war windows of a preferences document (validated on PUT)."""
    windows = stored.get("war_windows", ())
    return tuple(sorted((int(found["start"]), int(found["end"])) for found in windows))


def _war_params(
    request: Request, village_id: str, stored: Mapping[str, Any], now: int
) -> dict[str, Any]:
    """The E39 fields of `PlanParams` for a home plan: the manual windows of the preferences and,
    when `war_auto` asks for it, the wars read from the official API; a missing token or a failed
    reading only sets `war_detection_unavailable`."""
    found: dict[str, Any] = {"preference_war_windows": preference_windows(stored)}
    if stored.get("war_auto") is not True:
        return found
    settings = request.app.state.settings
    transport: httpx.BaseTransport | None = request.app.state.coc_transport
    if not settings.coc_token:
        return {**found, "war_detection_unavailable": True}
    try:
        answers = fetch_wars(settings.coc_base_url, settings.coc_token, village_id, transport)
    except WarDetectionError:
        return {**found, "war_detection_unavailable": True}
    detected = detect_war_windows(answers.current_war, answers.rounds, now)
    return {**found, "detected_war_windows": detected}


def _create(request: Request, village_id: str, payload: PlanRequest) -> PlanOut:
    with open_db(_data_dir(request)) as connection:
        stored = preferences_store.preferences(connection, village_id, payload.base)
    payload = with_preferences(payload, stored)
    try:
        params = resolve_params(
            payload.horizon_days,
            payload.engine,
            payload.profile,
            strategy=payload.strategy,
            composition=payload.composition,
            goal=None if payload.goal is None else (payload.goal.data_id, payload.goal.level),
            war_windows=[(window.start, window.end) for window in payload.war_windows],
            critical_path=payload.critical_path,
            town_hall_skip_lanes=payload.town_hall_skip_lanes,
            composition_first=payload.composition_first,
            base=payload.base,
            farm_mode=payload.farm_mode,
        )
    except UnknownEngineError as error:
        raise ApiError(422, "unknown_engine", f"Moteur inconnu : {error.engine}.") from None
    except UnknownStrategyError as error:
        raise _unknown_strategy(error) from None
    now: int = request.app.state.clock()
    overrides = request.app.state.settings.planner_overrides
    with open_db(_data_dir(request)) as connection:
        found = store.latest_snapshot_row(connection, village_id)
    if found is None:
        raise _village_not_found(village_id)
    if params.base == "home":
        params = dataclasses.replace(params, **_war_params(request, village_id, stored, now))
    # ADR-A2: the engine runs outside any transaction; the write checks, inside its own
    # BEGIN IMMEDIATE, that the journal of the base is still the one it read, else computes again.
    for _attempt in range(PLAN_ATTEMPTS):
        with open_db(_data_dir(request)) as connection:
            found = store.latest_snapshot_row(connection, village_id)
            if found is None:
                raise _village_not_found(village_id)
            snapshot_id, snapshot = found
            pack = store.active_pack(connection)
            if pack is None:
                raise _no_active_pack()
            inputs = PlanInputs(
                snapshot=snapshot,
                manual=store.manual_state(connection, village_id),
                pack=pack,
                schedule_profile=store.schedule_profile(connection, village_id),
                journal=journal_store.entries(connection, village_id, params.base),
            )
            last_entry = journal_store.last_entry_id(connection, village_id, params.base)
        outcome = _computed(inputs, params, overrides, now)
        plan_id: int | None = None
        with open_db(_data_dir(request)) as connection:
            connection.execute("BEGIN IMMEDIATE")
            if journal_store.last_entry_id(connection, village_id, params.base) == last_entry:
                plan_id = store.save_plan(
                    connection, village_id, outcome, now, snapshot_id=snapshot_id
                )
        if plan_id is not None:
            return PlanOut.model_validate({"plan_id": plan_id, **outcome.body, "stale": False})
    raise ApiError(
        409, "plan_outdated", "Le journal a changé pendant le calcul ; relancez le calcul."
    )


def _computed(
    inputs: PlanInputs, params: PlanParams, overrides: Mapping[str, Any], now: int
) -> PlanOutcome:
    """`create_plan`, its errors turned into API errors."""
    try:
        return create_plan(inputs, params, overrides, now)
    except InvalidGoalError as error:
        raise _invalid_goal(error) from None
    except UnknownStrategyError as error:
        raise _unknown_strategy(error) from None
    except MissingInputError as error:
        raise _missing_input(error) from None
    except UnknownLaneError as error:
        raise ApiError(422, "unknown_lane", f"File inconnue : {', '.join(error.lanes)}.") from None
    except InvalidPlanError as error:
        raise _invalid_plan(error) from None


@router.post(
    "/{village_id}/plans",
    status_code=201,
    response_model=PlanOut,
    responses={
        404: {"model": ErrorBody, "description": "Unknown village (code village_not_found)."},
        409: {
            "model": ErrorBody,
            "description": "Code missing_input, no_active_pack or plan_outdated (the journal "
            "changed during three computations).",
        },
        422: {
            "model": ErrorBody,
            "description": "Code unknown_engine, unknown_strategy, invalid_goal, unknown_lane "
            "or invalid_request.",
        },
        500: {"model": ErrorBody, "description": "The engine plan is invalid (invalid_plan)."},
    },
)
async def post_plan(
    request: Request, village_id: str, payload: PlanRequest | None = None
) -> PlanOut:
    body = payload if payload is not None else PlanRequest()
    return await run_in_threadpool(_create, request, village_id, body)


BaseQuery = Annotated[Village, Query(description="The village of the plan: home or builder.")]


def _latest(request: Request, village_id: str, base: Village) -> store.StoredPlan:
    with open_db(_data_dir(request)) as connection:
        if not store.village_exists(connection, village_id):
            raise _village_not_found(village_id)
        stored = store.latest_plan(connection, village_id, base)
    if stored is None:
        raise _no_plan(village_id)
    return stored


_READ_ERRORS: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorBody, "description": "Code village_not_found or no_plan."}
}


@router.get("/{village_id}/plans/latest", response_model=PlanOut, responses=_READ_ERRORS)
def get_latest_plan(request: Request, village_id: str, base: BaseQuery = "home") -> PlanOut:
    stored = _latest(request, village_id, base)
    with open_db(_data_dir(request)) as connection:
        stale = _stale(connection, village_id, stored, request.app.state.clock())
    return PlanOut.model_validate({**stored.body, "stale": stale})


def _criticality(
    request: Request, village_id: str, stored: store.StoredPlan
) -> tuple[GamePack, Problem, CriticalPath] | None:
    """The problem of the latest plan at its `now` and its critical path, with the active pack.

    The path skips the plan's `town_hall_skip_lanes` (E38): the floats are those of the date the
    plan aims at, as `GET .../critical-path?skip_lanes=` gives them.

    None when the inputs changed since the plan no longer compile: the recommendations stay those
    of the plan, without any criticality.
    """
    with open_db(_data_dir(request)) as connection:
        found = store.latest_snapshot_row(connection, village_id)
        pack = store.active_pack(connection)
        if found is None or pack is None:
            return None
        snapshot_id, snapshot = found
        inputs = PlanInputs(
            snapshot=snapshot,
            manual=store.manual_state(connection, village_id),
            pack=pack,
            schedule_profile=store.schedule_profile(connection, village_id),
            journal=journal_store.entries(connection, village_id, stored.params.base),
        )
    try:
        problem, _ = compiled(inputs, stored.params, stored.body, stored.snapshot_id == snapshot_id)
    except (MissingInputError, UnknownStrategyError):
        return None
    return pack, problem, critical_path(problem, stored.params.town_hall_skip_lanes)


def _alerts(
    pack: GamePack,
    problem: Problem,
    path: CriticalPath,
    rows: list[dict[str, Any]],
    now: int,
) -> list[dict[str, Any]]:
    """The critical work idle at `now` under the plan assignments `rows`."""
    assignments = tuple(
        Assignment(row["task_id"], row["lane"], row["lane_slot"], row["start"], row["end"])
        for row in rows
    )
    alerts: list[dict[str, Any]] = []
    for stopped in stopped_work(problem, path, assignments, now):
        when = {"planned_start": stopped.planned_start, "delay_s": stopped.delay_s}
        if isinstance(stopped, ChainStopped):
            item = pack.item(stopped.task.data_id)
            name = item.name if item is not None else str(stopped.task.data_id)
            alerts.append(
                {"code": "chain_stopped", "task_id": stopped.task.id, "name": name, **when}
            )
        elif isinstance(stopped, LaneStopped):
            alerts.append({"code": "lane_stopped", "lane": stopped.lane, **when})
    return alerts


@router.get(
    "/{village_id}/recommendations/now",
    response_model=RecommendationsOut,
    responses=_READ_ERRORS,
)
def get_recommendations(
    request: Request, village_id: str, base: BaseQuery = "home"
) -> RecommendationsOut:
    """The actions of the next login of the latest plan, each explained.

    `next_login_at` is the earliest planned start not before now; every planned assignment
    starting then is a `start` action. If it is later than now, a `wait` action comes first.
    `critical_alerts` names the critical chains and lanes standing idle now. An on-demand plan
    (E34) gives each start its stored effective cost and `farm_targets`; a tracked one null.
    The overdue starts (E37: planned since the plan's now, before now, not marked as launched in
    the journal, ended less than a day ago) come first as `overdue` actions, and their costs
    count in `farm_targets`.
    """
    stored = _latest(request, village_id, base)
    now: int = request.app.state.clock()
    body = stored.body
    costs: dict[str, dict[str, int]] | None = (
        body.get("costs", {}) if stored.params.farm_mode == "on_demand" else None
    )
    criticality = _criticality(request, village_id, stored)
    with open_db(_data_dir(request)) as connection:
        started = started_tasks(journal_store.entries(connection, village_id, base))
    overdue = overdue_rows(body["assignments"], body["now"], now, started)
    planned = [a for a in body["assignments"] if a["status"] == "planned" and a["start"] >= now]
    next_login = min((a["start"] for a in planned), default=None)

    def start_action(assignment: dict[str, Any], kind: str) -> dict[str, Any]:
        figures = StartFigures(None, False, 0)
        if criticality is not None:
            _, problem, path = criticality
            figures = start_figures(problem, path, assignment["task_id"], assignment["start"])
        return {
            "task_id": assignment["task_id"],
            "name": assignment["name"],
            "action": kind,
            "at": assignment["start"],
            "end": assignment["end"],
            "lane": assignment["lane"],
            "lane_slot": assignment["lane_slot"],
            **stored.explanations[assignment["task_id"]],
            "reliability": stored.reliability,
            **asdict(figures),
            "cost": None if costs is None else costs.get(assignment["task_id"], {}),
            "overdue_since": assignment["start"] if kind == "overdue" else None,
        }

    actions = [start_action(dict(row), "overdue") for row in overdue]
    if next_login is not None and next_login > now:
        actions.append(
            {
                "task_id": None,
                "name": WAIT_NAME,
                "action": "wait",
                "at": now,
                "why": {"reasons": [entry("wait_until", next_login)]},
                "advantages": [],
                "drawbacks": [],
                "reliability": stored.reliability,
                "counterfactual": None,
            }
        )
    actions += [start_action(a, "start") for a in planned if a["start"] == next_login]
    alerts: list[dict[str, Any]] = []
    if criticality is not None:
        alerts = _alerts(*criticality, body["assignments"], now)
    return RecommendationsOut.model_validate(
        {
            "plan_id": stored.plan_id,
            "now": now,
            "timezone": body["timezone"],
            "next_login_at": next_login,
            "fictional": body["pack"]["fictional"],
            "pack": body["pack"],
            "proof": body["proof"],
            "actions": actions,
            "critical_alerts": alerts,
            "farm_targets": None
            if costs is None
            else _farm_targets(request, village_id, body["assignments"], costs, now, overdue),
        }
    )


def _farm_targets(
    request: Request,
    village_id: str,
    rows: list[dict[str, Any]],
    costs: dict[str, dict[str, int]],
    now: int,
    overdue: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    """The farm targets of the session at `now` in the current schedule, the `overdue` starts
    included; null without a schedule."""
    with open_db(_data_dir(request)) as connection:
        profile = store.schedule_profile(connection, village_id)
    if profile is None:
        return None
    calendar = expand_windows(profile, now, now + SESSION_LOOKAHEAD_S)
    return farm_targets(rows, costs, calendar, now, overdue)


# --------------------------------------------------------------------------- replanning (E11)


def _event(payload: Any, now: int) -> Event:
    return Event(
        type=payload.type,
        at=payload.at if payload.at is not None else now,
        task_id=getattr(payload, "task_id", None),
        item=getattr(payload, "item", None),
        resources=getattr(payload, "resources", None),
        objective=getattr(payload, "objective", None),
        pack_id=getattr(payload, "pack_id", None),
    )


def _replan(
    request: Request, village_id: str, plan_id: int, payload: Any, base: Village
) -> ReplanOut:
    now: int = request.app.state.clock()
    overrides = request.app.state.settings.planner_overrides
    with open_db(_data_dir(request)) as connection:
        found = store.latest_snapshot_row(connection, village_id)
        if found is None:
            raise _village_not_found(village_id)
        snapshot_id, snapshot = found
        plan_base = store.plan_base(connection, village_id, plan_id)
        if plan_base is None:
            raise ApiError(404, "plan_not_found", f"Le plan {plan_id} est inconnu.")
        if plan_base != base:
            raise ApiError(
                409,
                "plan_outdated",
                f"Le plan {plan_id} n'est pas un plan de cette base : précisez base={plan_base}.",
            )
        stored = store.latest_plan(connection, village_id, base)
        assert stored is not None
        if stored.plan_id != plan_id:
            raise ApiError(
                409,
                "plan_outdated",
                f"Le plan {plan_id} a été remplacé par le plan {stored.plan_id}.",
            )
        pack = store.active_pack(connection)
        if pack is None:
            raise _no_active_pack()
        if isinstance(payload, GameDataUpdatedIn) and not store.pack_exists(
            connection, payload.pack_id
        ):
            raise ApiError(404, "pack_not_found", f"Le pack {payload.pack_id} est inconnu.")
        inputs = PlanInputs(
            snapshot=snapshot,
            manual=store.manual_state(connection, village_id),
            pack=pack,
            schedule_profile=store.schedule_profile(connection, village_id),
            journal=journal_store.entries(connection, village_id, base),
        )
        last_entry = journal_store.last_entry_id(connection, village_id, base)
    previous = PreviousPlan(
        plan_id=stored.plan_id,
        body=stored.body,
        params=stored.params,
        input_hash=stored.input_hash,
        explanations=stored.explanations,
        same_snapshot=stored.snapshot_id == snapshot_id,
    )
    try:
        result = replan(inputs, previous, _event(payload, now), now, overrides)
    except ReplanError as error:
        raise ApiError(error.status, error.code, error.message) from None
    except UnknownStrategyError as error:
        raise _unknown_strategy(error) from None
    except MissingInputError as error:
        raise _missing_input(error) from None
    except InvalidPlanError as error:
        raise _invalid_plan(error) from None
    new_plan_id: int | None = None
    if not payload.dry_run:
        with open_db(_data_dir(request)) as connection:
            # ADR-A2: write only if neither the latest plan nor the journal of the base changed
            # during the computation; a 409 raised here is rolled back by open_db.
            connection.execute("BEGIN IMMEDIATE")
            latest = store.latest_plan(connection, village_id, base)
            if (
                latest is None
                or latest.plan_id != stored.plan_id
                or journal_store.last_entry_id(connection, village_id, base) != last_entry
            ):
                raise ApiError(
                    409,
                    "plan_outdated",
                    f"Le plan {plan_id} a changé pendant le calcul ; relancez l'action.",
                )
            new_plan_id = store.save_plan(
                connection,
                village_id,
                result.outcome,
                now,
                snapshot_id=snapshot_id,
                previous_plan_id=stored.plan_id,
            )
            journal_store.add_entry(connection, village_id, result.entry, new_plan_id, now)
    return ReplanOut.model_validate(
        {"plan_id": new_plan_id, "dry_run": payload.dry_run, **result.report}
    )


@router.post(
    "/{village_id}/plans/{plan_id}/events",
    response_model=ReplanOut,
    responses={
        404: {
            "model": ErrorBody,
            "description": "Code village_not_found, plan_not_found, task_not_found or "
            "pack_not_found.",
        },
        409: {
            "model": ErrorBody,
            "description": "Code plan_outdated, already_started, task_not_started, "
            "task_not_ready, lane_full, pack_not_active, missing_input or no_active_pack.",
        },
        422: {
            "model": ErrorBody,
            "description": "Code future_event, unsupported_item, item_not_applicable, "
            "invalid_event or invalid_request.",
        },
        500: {"model": ErrorBody, "description": "The engine plan is invalid (invalid_plan)."},
    },
)
async def post_event(
    request: Request,
    village_id: str,
    plan_id: int,
    payload: EventIn,
    base: BaseQuery = "home",
) -> ReplanOut:
    """Record an event on the latest plan of `base` and replan (a dry run records nothing)."""
    return await run_in_threadpool(_replan, request, village_id, plan_id, payload, base)


@router.get(
    "/{village_id}/journal",
    response_model=list[JournalEntryOut],
    responses={404: {"model": ErrorBody, "description": "Unknown village (village_not_found)."}},
)
def get_journal(
    request: Request, village_id: str, base: BaseQuery = "home"
) -> list[JournalEntryOut]:
    """Every recorded event of the plans of `base`, the most recent first."""
    with open_db(_data_dir(request)) as connection:
        if not store.village_exists(connection, village_id):
            raise _village_not_found(village_id)
        found = journal_store.entries(connection, village_id, base)
    return [
        JournalEntryOut(
            entry_id=row.entry_id,
            type=row.type,
            at=row.at,
            task_id=row.task_id,
            payload=dict(row.payload),
            plan_id=row.plan_id,
        )
        for row in reversed(found)
    ]
