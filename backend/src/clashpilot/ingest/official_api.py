"""Client of the official Clash of Clans API: the player (GET /players/{tag}), level matching,
and the wars of the player's clan (E39).

The API gives troops, heroes, spells and hero equipment only: no building, timer or resource.
The token is never written to a log or a message, and upstream messages are never forwarded.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

from clashpilot.gamedata.pack import GamePack
from clashpilot.ingest.state import VillageSnapshot

# API section -> the name used in answers.
SECTIONS = {
    "troops": "troops",
    "heroes": "heroes",
    "spells": "spells",
    "heroEquipment": "equipment",
}
# API section -> the kinds of pack items it lists (siege machines and pets come with the troops).
KINDS = {
    "troops": frozenset({"troop", "siege", "pet"}),
    "heroes": frozenset({"hero"}),
    "spells": frozenset({"spell"}),
    "heroEquipment": frozenset({"equipment"}),
}
TIMEOUT_S = 10.0
# The war detection runs inside `POST plans`: each request is short and the whole reading has a
# budget, after which the plan is computed without the detected wars.
WAR_TIMEOUT_S = 3.0
WAR_BUDGET_S = 8.0
UNKNOWN_WAR_TAG = "#0"  # a league war not created yet
LEAGUE_STATES = frozenset({"preparation", "inWar"})


class CocApiError(Exception):
    """An upstream failure, already translated to our status, code and French message."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.status = status
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ApiLevel:
    data_id: int
    name: str
    section: str
    from_level: int
    level: int


@dataclass(frozen=True)
class ApiConflict:
    name: str
    section: str
    level: int | None
    reason: str


def _unexpected() -> CocApiError:
    return CocApiError(502, "coc_unexpected_response", "L'API officielle a répondu de travers.")


def _failure(response: httpx.Response) -> CocApiError:
    status = response.status_code
    reason = ""
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict) and isinstance(body.get("reason"), str):
        reason = body["reason"]
    if status == 403 and reason == "accessDenied.invalidIp":
        return CocApiError(
            502,
            "coc_access_denied",
            "L'API officielle refuse la clé : l'adresse IP actuelle n'est pas celle de la clé.",
        )
    if status in (401, 403):
        return CocApiError(502, "coc_access_denied", "L'API officielle a refusé la clé.")
    if status == 404:
        return CocApiError(404, "coc_player_not_found", "Le joueur est introuvable côté API.")
    if status == 429:
        return CocApiError(
            503, "coc_rate_limited", "L'API officielle limite le débit : réessaie plus tard."
        )
    if status >= 500:
        return CocApiError(503, "coc_unavailable", "L'API officielle est indisponible.")
    return _unexpected()


def fetch_player(
    base_url: str,
    token: str,
    tag: str,
    transport: httpx.BaseTransport | None = None,
) -> Mapping[str, Any]:
    """GET /players/%23{tag} with a Bearer token; raise CocApiError on any failure."""
    url = f"{base_url.rstrip('/')}/players/%23{quote(tag, safe='')}"
    try:
        with httpx.Client(transport=transport, timeout=TIMEOUT_S) as client:
            response = client.get(url, headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError:
        # The error text is dropped: it may carry request details.
        raise CocApiError(503, "coc_unavailable", "L'API officielle est injoignable.") from None
    if response.status_code != 200:
        raise _failure(response)
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise _unexpected()
    return body


def match_levels(
    player: Mapping[str, Any], snapshot: VillageSnapshot, pack: GamePack | None
) -> tuple[list[ApiLevel], list[ApiConflict]]:
    """Compare the API levels with the export, by name through the active pack.

    Returns the entries whose level differs from the export's, and the entries that cannot be
    compared: a name the pack does not know, or an item absent from the export. Entries of the
    builder base are ignored.
    """
    # Names are matched among the home-village items of the kinds the API section lists.
    ids_by_name: dict[tuple[str, str], int] = {}
    if pack is not None:
        for known in pack.data.items:
            if known.village != "home":
                continue
            for api_section, kinds in KINDS.items():
                if known.kind in kinds:
                    ids_by_name.setdefault((api_section, known.name), known.data_id)
    exported: dict[int, int] = {}
    for item in snapshot.items:
        if item.level is not None:
            exported[item.data_id] = max(item.level, exported.get(item.data_id, item.level))

    updated: list[ApiLevel] = []
    conflicts: list[ApiConflict] = []
    for api_section, section in SECTIONS.items():
        entries = player.get(api_section)
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                continue
            if entry.get("village", "home") != "home":
                continue
            name = entry["name"]
            raw_level = entry.get("level")
            level = (
                raw_level
                if isinstance(raw_level, int) and not isinstance(raw_level, bool)
                else None
            )
            data_id = ids_by_name.get((api_section, name))
            if data_id is None or level is None:
                reason = "unknown_name" if data_id is None else "invalid_level"
                conflicts.append(ApiConflict(name, section, level, reason))
            elif data_id not in exported:
                conflicts.append(ApiConflict(name, section, level, "not_in_export"))
            elif exported[data_id] != level:
                updated.append(ApiLevel(data_id, name, section, exported[data_id], level))
    return updated, conflicts


class WarDetectionError(Exception):
    """The wars could not be read: an error answer, a timeout or the budget spent. It carries no
    detail, since upstream texts may hold the token."""


@dataclass(frozen=True)
class WarAnswers:
    """What the detection read: the classic war (None without clan) and, per league round, the
    clan's war (None for a round not created yet, `{}` for a round without war of the clan)."""

    current_war: Mapping[str, Any] | None
    rounds: tuple[Mapping[str, Any] | None, ...]


def _tag(tag: str) -> str:
    return quote(tag, safe="")


def _war_tags(league_round: Any) -> list[str]:
    tags = league_round.get("warTags") if isinstance(league_round, dict) else None
    return [tag for tag in tags if isinstance(tag, str)] if isinstance(tags, list) else []


def _takes_part(war: Mapping[str, Any], clan_tag: str) -> bool:
    for side in ("clan", "opponent"):
        team = war.get(side)
        if isinstance(team, dict) and team.get("tag") == clan_tag:
            return True
    return False


def fetch_wars(
    base_url: str,
    token: str,
    player_tag: str,
    transport: httpx.BaseTransport | None = None,
    *,
    budget_s: float = WAR_BUDGET_S,
    monotonic: Callable[[], float] = time.monotonic,
) -> WarAnswers:
    """Read the player's clan, its classic war, its league group and the clan's league wars.

    `player_tag` is the export tag without `#`. A player without clan gives no war; a league group
    answering 404 means no league. Raises `WarDetectionError` on anything else that fails.
    """
    root = base_url.rstrip("/")
    deadline = monotonic() + budget_s
    headers = {"Authorization": f"Bearer {token}"}

    with httpx.Client(transport=transport, timeout=WAR_TIMEOUT_S) as client:

        def get(path: str, *, missing_ok: bool = False) -> Mapping[str, Any] | None:
            if monotonic() > deadline:
                raise WarDetectionError
            try:
                response = client.get(f"{root}{path}", headers=headers)
            except httpx.HTTPError:
                raise WarDetectionError from None
            if missing_ok and response.status_code == 404:
                return None
            if response.status_code != 200:
                raise WarDetectionError
            try:
                body = response.json()
            except ValueError:
                raise WarDetectionError from None
            if not isinstance(body, dict):
                raise WarDetectionError
            return body

        player = get(f"/players/%23{_tag(player_tag)}")
        clan = player.get("clan") if player is not None else None
        clan_tag = clan.get("tag") if isinstance(clan, dict) else None
        if not isinstance(clan_tag, str) or not clan_tag:
            return WarAnswers(None, ())
        current_war = get(f"/clans/{_tag(clan_tag)}/currentwar")
        group = get(f"/clans/{_tag(clan_tag)}/currentwar/leaguegroup", missing_ok=True)
        rounds: list[Mapping[str, Any] | None] = []
        if group is not None and group.get("state") in LEAGUE_STATES:
            listed = group.get("rounds")
            for league_round in listed if isinstance(listed, list) else []:
                tags = _war_tags(league_round)
                created = [tag for tag in tags if tag != UNKNOWN_WAR_TAG]
                found: Mapping[str, Any] | None = None if len(created) < len(tags) else {}
                for war_tag in created:
                    war = get(f"/clanwarleagues/wars/{_tag(war_tag)}")
                    if war is not None and _takes_part(war, clan_tag):
                        found = war
                        break
                rounds.append(found)
        return WarAnswers(current_war, tuple(rounds))
