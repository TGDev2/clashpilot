"""Preference routes (E35, ADR-F2): the plan options a village keeps for each base.

`GET/PUT /api/villages/{village_id}/preferences?base=` read and replace one document per village
and base (`home` by default, or `builder`), holding any subset of `strategy`, `composition`,
`critical_path`, `town_hall_skip_lanes` and `composition_first` (no farm mode since T06: a
document naming one is refused). `POST plans` takes
each key its body lacks from the document of the plan's base. The keys are validated as in
`POST plans`, by the same model and `resolve_params`; a skipped lane is only checked against the
compiled problem, so an unknown one is refused by the next `POST plans` (422 `unknown_lane`).

E39 adds `war_auto` (detect the wars through the official API at each home plan) and
`war_windows` (manual windows, never empty: a document without window leaves the key out, as the
frozen E35 test refuses `[]`); both stay out of the `POST plans` body. GET of the home base adds
`detected_war_windows` while `war_auto` is on: the windows detected for the latest home plan.
"""

from __future__ import annotations

import sqlite3
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from clashpilot.api.errors import ApiError
from clashpilot.api.routers.gamedata import ErrorBody
from clashpilot.api.routers.plans import BaseQuery, PlanPreferences, WarWindow
from clashpilot.planning.service import UnknownStrategyError, resolve_params
from clashpilot.storage import plans as plans_store
from clashpilot.storage import preferences as store
from clashpilot.storage.db import open_db

router = APIRouter(prefix="/api/villages", tags=["preferences"])


class VillagePreferences(PlanPreferences):
    """The stored document: the `POST plans` keys of `PlanPreferences` and the war keys (E39)."""

    war_auto: bool = False
    war_windows: list[WarWindow] = Field(default_factory=list, min_length=1)


class DetectedWarWindow(BaseModel):
    """A war read from the official API (`api`) or estimated from the league rounds."""

    model_config = ConfigDict(extra="forbid", strict=True)

    start: int
    end: int
    source: Literal["api", "estimated"]
    label: str


class PreferencesOut(VillagePreferences):
    detected_war_windows: list[DetectedWarWindow] = Field(default_factory=list)


_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorBody, "description": "Unknown village (code village_not_found)."}
}


def _data_dir(request: Request) -> Path:
    data_dir: Path = request.app.state.settings.data_dir
    return data_dir


def _village_not_found(village_id: str) -> ApiError:
    return ApiError(404, "village_not_found", f"Le village {village_id} est introuvable.")


def _validated(document: VillagePreferences) -> dict[str, Any]:
    """The keys the document holds, once `resolve_params` accepts them as `POST plans` does."""
    try:
        resolve_params(
            None,
            None,
            None,
            strategy=document.strategy,
            composition=document.composition,
            critical_path=document.critical_path,
            town_hall_skip_lanes=document.town_hall_skip_lanes,
            composition_first=document.composition_first,
        )
    except UnknownStrategyError as error:
        raise ApiError(422, "unknown_strategy", f"Stratégie inconnue : {error.strategy}.") from None
    return document.model_dump(mode="json", exclude_unset=True)


def _with_detected(
    connection: sqlite3.Connection, village_id: str, base: str, document: dict[str, Any]
) -> dict[str, Any]:
    """`document` with the windows detected for the latest home plan, while `war_auto` is on."""
    if base != "home" or document.get("war_auto") is not True:
        return document
    latest = plans_store.latest_plan(connection, village_id, "home")
    detected = () if latest is None else latest.params.detected_war_windows
    return {**document, "detected_war_windows": [asdict(found) for found in detected]}


@router.get(
    "/{village_id}/preferences",
    response_model=PreferencesOut,
    response_model_exclude_unset=True,
    responses={
        **_NOT_FOUND,
        422: {"model": ErrorBody, "description": "Code invalid_request."},
    },
)
def get_preferences(request: Request, village_id: str, base: BaseQuery = "home") -> Any:
    """The stored preferences of the village and base, `{}` when there are none."""
    with open_db(_data_dir(request)) as connection:
        if not plans_store.village_exists(connection, village_id):
            raise _village_not_found(village_id)
        return _with_detected(
            connection, village_id, base, store.preferences(connection, village_id, base)
        )


@router.put(
    "/{village_id}/preferences",
    response_model=PreferencesOut,
    response_model_exclude_unset=True,
    responses={
        **_NOT_FOUND,
        422: {"model": ErrorBody, "description": "Code unknown_strategy or invalid_request."},
    },
)
def put_preferences(
    request: Request, village_id: str, document: VillagePreferences, base: BaseQuery = "home"
) -> Any:
    """Replace the preferences of the village and base."""
    stored = _validated(document)
    now: int = request.app.state.clock()
    with open_db(_data_dir(request)) as connection:
        if not plans_store.village_exists(connection, village_id):
            raise _village_not_found(village_id)
        store.put_preferences(connection, village_id, base, stored, now)
    return stored
