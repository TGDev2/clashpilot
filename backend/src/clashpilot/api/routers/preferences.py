"""Preference routes (E35, ADR-F2): the plan options a village keeps for each base.

`GET/PUT /api/villages/{village_id}/preferences?base=` read and replace one document per village
and base (`home` by default, or `builder`), holding any subset of `farm_mode`, `strategy`,
`composition`, `critical_path`, `town_hall_skip_lanes` and `composition_first`. `POST plans` takes
each key its body lacks from the document of the plan's base. The keys are validated as in
`POST plans`, by the same model and `resolve_params`; a skipped lane is only checked against the
compiled problem, so an unknown one is refused by the next `POST plans` (422 `unknown_lane`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request

from clashpilot.api.errors import ApiError
from clashpilot.api.routers.gamedata import ErrorBody
from clashpilot.api.routers.plans import BaseQuery, PlanPreferences
from clashpilot.planning.service import UnknownStrategyError, resolve_params
from clashpilot.storage import plans as plans_store
from clashpilot.storage import preferences as store
from clashpilot.storage.db import open_db

router = APIRouter(prefix="/api/villages", tags=["preferences"])

_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorBody, "description": "Unknown village (code village_not_found)."}
}


def _data_dir(request: Request) -> Path:
    data_dir: Path = request.app.state.settings.data_dir
    return data_dir


def _village_not_found(village_id: str) -> ApiError:
    return ApiError(404, "village_not_found", f"Le village {village_id} est introuvable.")


def _validated(document: PlanPreferences) -> dict[str, Any]:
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
            farm_mode=document.farm_mode,
        )
    except UnknownStrategyError as error:
        raise ApiError(422, "unknown_strategy", f"Stratégie inconnue : {error.strategy}.") from None
    return document.model_dump(mode="json", exclude_unset=True)


@router.get(
    "/{village_id}/preferences",
    response_model=PlanPreferences,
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
        return store.preferences(connection, village_id, base)


@router.put(
    "/{village_id}/preferences",
    response_model=PlanPreferences,
    response_model_exclude_unset=True,
    responses={
        **_NOT_FOUND,
        422: {"model": ErrorBody, "description": "Code unknown_strategy or invalid_request."},
    },
)
def put_preferences(
    request: Request, village_id: str, document: PlanPreferences, base: BaseQuery = "home"
) -> Any:
    """Replace the preferences of the village and base."""
    stored = _validated(document)
    now: int = request.app.state.clock()
    with open_db(_data_dir(request)) as connection:
        if not plans_store.village_exists(connection, village_id):
            raise _village_not_found(village_id)
        store.put_preferences(connection, village_id, base, stored, now)
    return stored
