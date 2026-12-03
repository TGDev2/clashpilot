"""Acceptance tests for E39: war windows for every strategy, detected through the official API
(SPEC constat 3, ADR-G1, ADR-G2). Frozen with the task.

A hero must stay available during a war: no hero upgrade may run between the start and the end
of a war (ADR-G1). The windows were only known to the `war_cwl` strategy, through the body of
`POST plans`. The village preferences now hold manual windows and a switch that detects the wars
through the official API at each plan; the windows become `hero_blackouts` of every home plan,
whatever the strategy. The token stays in the settings only (ADR-G2).

Shapes that the task text leaves open are fixed here:

- Preferences (`PUT/GET .../preferences`, E35): two more keys, `war_auto` (a JSON boolean) and
  `war_windows` (a list of `{start, end}` UTC epoch integers, `end` strictly after `start`),
  validated like the other keys (422 `invalid_request`, the stored document unchanged) and stored
  as received. An empty `war_windows` list stays refused: the frozen E35 test
  `test_an_unknown_key_is_refused_with_invalid_request` sends `{"war_windows": []}` and expects
  422; a document without manual window leaves the key out.
- GET (and the PUT answer) may add the read-only key `detected_war_windows`; these tests compare
  the stored document without it. After a `POST plans` that ran a detection, GET answers
  `detected_war_windows` = the windows of that detection, `[{start, end, source, label}]`, source
  `"api"` or `"estimated"`, label a non-empty string, in any order (none detected: `[]` or absent).
- The manual windows of the home preferences are hero blackouts of every home plan, whatever the
  strategy, in addition to the body's `war_windows` of `war_cwl`. A builder plan never takes them:
  home windows do not apply to it, and builder preferences holding `war_windows` are either
  refused (422 `invalid_request`) or stored and ignored.
- Detection runs at each `POST plans` of the home base when `war_auto` is true and
  `Settings.coc_token` is set. Every request is a GET through `app.state.coc_transport`, carries
  `Authorization: Bearer <token>`, percent-encodes the tags (`%23`) and has a timeout of at most
  5 s for connect, read, write and pool (httpx puts them in `request.extensions["timeout"]`). The
  player tag is the export's `tag`. The first request is `GET /players/{tag}`; then, for the
  player's `clan.tag`, `GET /clans/{tag}/currentwar` (classic war) and
  `GET /clans/{tag}/currentwar/leaguegroup` (league rounds, `rounds[].warTags`); then
  `GET /clanwarleagues/wars/{warTag}` for each war of the clan in a round (a war is the clan's when
  its `clan.tag` or its `opponent.tag` is the clan's; other tags of a round may be read too). A
  `"#0"` tag is never requested.
- A war in state `preparation` or `inWar` gives the window
  `[max(now, preparationStartTime), endTime]` (dates `YYYYMMDDTHHMMSS.000Z`, UTC), source `api`;
  `warEnded` and `notInWar` give none. A round whose tags are all `"#0"` gives an `estimated`
  window ending 24 h after the clan's previous round (itself possibly estimated) and starting
  between now and that previous round's end (so the league stays covered without a gap).
- Not errors (no warning): a player without `clan` (only the player is requested, no window), a
  classic war `notInWar`, a `leaguegroup` answering 404 `{"reason": "notFound"}` or
  `{"state": "notInWar"}`.
- Errors: `war_auto` without token (no request at all), any other non-200 answer or a transport
  error / timeout at any step: the plan (POST answer and `plans/latest`) carries the warning
  `war_detection_unavailable` and its assignments are those of the same request with `war_auto`
  false (manual windows only: nothing of a partial detection is kept).
- Without `war_auto` (absent or false) no request is made, even with a token and a transport.
- The token appears in no answer body, no log record, nothing printed and no file of the data
  directory, even when the upstream answer or the transport error carries it.

Fixture: the E34/E35 home village (pack `fictional_pack_critical.json`, export
`fictional_export_critical.json`, no manual input, plans `farm_mode: on_demand`, engine `rollout`,
profile `repro`), schedule in UTC with a daily sleep 12:00-16:00. Now N is 08:00 UTC, so N + 30 h
(14:00) is asleep and the first instant a start is accepted after it is N + 32 h (16:00). Today
the hero's next level `9200004:0:2` starts at N; once [N, N + 30 h] is blocked it starts at
N + 32 h under every strategy. All clan and war tags are fictional (letters outside the game's tag
alphabet).
"""

from __future__ import annotations

import dataclasses
import datetime
import json
import logging
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import httpx
import pytest
from fastapi.testclient import TestClient

import clashpilot.planning  # noqa: F401  (registers the engines)
from clashpilot.api.app import create_app
from clashpilot.settings import Settings

HOUR = 3600

BACKEND = Path(__file__).resolve().parents[2]
FIXTURES = BACKEND / "tests" / "fixtures"
CRITICAL_PACK = FIXTURES / "packs" / "fictional_pack_critical.json"
CRITICAL_EXPORT = FIXTURES / "exports" / "fictional_export_critical.json"
BUILDER_PACK = FIXTURES / "packs" / "fictional_pack_builder_base.json"
BUILDER_EXPORT = FIXTURES / "exports" / "fictional_export_builder_base.json"

NOW = 1_795_766_400  # 2026-11-27T08:00:00Z
VILLAGE = "FICTIFCRIT"  # the village of the critical export, tag "#FICTIFCRIT"
BB_NOW = 1_795_852_800  # 2026-11-28T08:00:00Z
BB_VILLAGE = "FICTIFOUVR"  # the village of the builder base export

HERO = 9200004  # the hero of the critical pack (tag hero, builder lane)
HERO_NEXT = f"{HERO}:0:2"  # its next level, ready now
BB_HERO_NEXT = "9400007:0:3"  # the builder base hero level planned after its running job

TOKEN = "fictif-jeton-E39-a-ne-jamais-divulguer"
COC_BASE = "https://coc.fictif.example/v1"
MAX_TIMEOUT_S = 5.0

CLAN = "#FICTIFCLAN"
WARNING = "war_detection_unavailable"

PLAN: dict[str, Any] = {"engine": "rollout", "profile": "repro", "farm_mode": "on_demand"}
SLEEP_PROFILE: dict[str, Any] = {
    "tz": "UTC",
    "weekly": [{"weekday": None, "start": "12:00", "end": "16:00", "kind": "sleep"}],
    "exceptions": [],
    "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
}
AWAKE_PROFILE: dict[str, Any] = {**SLEEP_PROFILE, "weekly": []}

STRATEGIES = [
    "balanced",
    "offense",
    "defense",
    "th_rush",
    "heroes",
    "war_cwl",
    "low_play",
    "resources",
    "finish_th",
    "custom_goal",
]

Window = tuple[int, int]


def window(start: int, end: int) -> dict[str, int]:
    return {"start": start, "end": end}


# --------------------------------------------------------------------------- fake official API


def stamp(epoch: int) -> str:
    """An official API date, e.g. 20261203T170000.000Z."""
    return datetime.datetime.fromtimestamp(epoch, datetime.UTC).strftime("%Y%m%dT%H%M%S.000Z")


def war(
    state: str,
    prep: int,
    start: int,
    end: int,
    *,
    clan: str = CLAN,
    opponent: str = "#FICTIFRIVAL",
) -> dict[str, Any]:
    return {
        "state": state,
        "teamSize": 15,
        "preparationStartTime": stamp(prep),
        "startTime": stamp(start),
        "endTime": stamp(end),
        "clan": {"tag": clan, "name": "Clan imaginaire", "members": []},
        "opponent": {"tag": opponent, "name": "Clan rival imaginaire", "members": []},
    }


NOT_IN_WAR: dict[str, Any] = {"state": "notInWar"}
NOT_FOUND: dict[str, Any] = {"reason": "notFound"}

Answer = tuple[int, Any] | Callable[[httpx.Request], httpx.Response]


def player(tag: str, clan: str | None = CLAN) -> dict[str, Any]:
    body: dict[str, Any] = {"tag": tag, "name": "Joueur imaginaire", "townHallLevel": 11}
    if clan is not None:
        body["clan"] = {"tag": clan, "name": "Clan imaginaire", "clanLevel": 5}
    return body


def player_path(village_id: str) -> str:
    return f"/players/#{village_id}"


CURRENTWAR = f"/clans/{CLAN}/currentwar"
LEAGUEGROUP = f"/clans/{CLAN}/currentwar/leaguegroup"


def war_path(tag: str) -> str:
    return f"/clanwarleagues/wars/{tag}"


def league_group(rounds: list[list[str]]) -> dict[str, Any]:
    return {
        "state": "inWar",
        "season": "2026-11",
        "clans": [{"tag": CLAN, "name": "Clan imaginaire", "clanLevel": 5}],
        "rounds": [{"warTags": tags} for tags in rounds],
    }


def league30(now: int, village_id: str = VILLAGE) -> dict[str, Answer]:
    """A league whose current war of the clan ends at now + 30 h, nothing after it."""
    ended = (now - 66 * HOUR, now - 42 * HOUR, now - 18 * HOUR)
    running = (now - 20 * HOUR, now - 2 * HOUR, now + 30 * HOUR)
    return {
        player_path(village_id): (200, player(f"#{village_id}")),
        CURRENTWAR: (200, NOT_IN_WAR),
        LEAGUEGROUP: (
            200,
            league_group([["#FICTIFWUNA", "#FICTIFWUNB"], ["#FICTIFWDEA", "#FICTIFWDEB"]]),
        ),
        war_path("#FICTIFWUNA"): (200, war("warEnded", *ended)),
        war_path("#FICTIFWUNB"): (
            200,
            war("warEnded", *ended, clan="#FICTIFAUTRE", opponent="#FICTIFTIERS"),
        ),
        war_path("#FICTIFWDEA"): (
            200,
            war("inWar", *running, clan="#FICTIFAUTRE", opponent="#FICTIFTIERS"),
        ),
        # The clan is the opponent in this one.
        war_path("#FICTIFWDEB"): (
            200,
            war("inWar", *running, clan="#FICTIFRIVAL", opponent=CLAN),
        ),
    }


LEAGUE30_WINDOW: Window = (NOW, NOW + 30 * HOUR)
LEAGUE30_CLAN_WARS = ("#FICTIFWUNA", "#FICTIFWDEB")


def league_with_estimates(now: int) -> dict[str, Answer]:
    """Round 1 ended, round 2 at war, round 3 in preparation, rounds 4 and 5 not created yet."""
    r1 = (now - 66 * HOUR, now - 42 * HOUR, now - 18 * HOUR)
    r2 = (now - 42 * HOUR, now - 18 * HOUR, now + 6 * HOUR)
    r3 = (now - 18 * HOUR, now + 6 * HOUR, now + 30 * HOUR)
    others: dict[str, Any] = {"clan": "#FICTIFAUTRE", "opponent": "#FICTIFTIERS"}
    return {
        player_path(VILLAGE): (200, player(f"#{VILLAGE}")),
        CURRENTWAR: (200, NOT_IN_WAR),
        LEAGUEGROUP: (
            200,
            league_group(
                [
                    ["#FICTIFWUNA", "#FICTIFWUNB"],
                    ["#FICTIFWDEA", "#FICTIFWDEB"],
                    ["#FICTIFWTRA", "#FICTIFWTRB"],
                    ["#0", "#0"],
                    ["#0", "#0"],
                ]
            ),
        ),
        war_path("#FICTIFWUNA"): (200, war("warEnded", *r1)),
        war_path("#FICTIFWUNB"): (200, war("warEnded", *r1, **others)),
        war_path("#FICTIFWDEA"): (200, war("inWar", *r2, **others)),
        war_path("#FICTIFWDEB"): (200, war("inWar", *r2, clan="#FICTIFRIVAL", opponent=CLAN)),
        war_path("#FICTIFWTRA"): (200, war("preparation", *r3)),
        war_path("#FICTIFWTRB"): (200, war("preparation", *r3, **others)),
    }


ESTIMATES_CLAN_WARS = ("#FICTIFWUNA", "#FICTIFWDEB", "#FICTIFWTRA")
# (start, end) of the api windows, then the ends of the estimated rounds 4 and 5.
ESTIMATES_API: list[Window] = [(NOW, NOW + 6 * HOUR), (NOW, NOW + 30 * HOUR)]
ESTIMATED_ENDS = [NOW + 54 * HOUR, NOW + 78 * HOUR]


class FakeCoc:
    """The official API behind an httpx MockTransport: records every request, answers by path."""

    def __init__(self, routes: Mapping[str, Answer]) -> None:
        self.routes: dict[str, Answer] = dict(routes)
        self.requests: list[httpx.Request] = []
        self.transport = httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = self.path_of(request)
        answer = self.routes.get(path)
        if answer is None:
            return httpx.Response(404, json={"reason": "notFound", "message": "Not found"})
        if callable(answer):
            return answer(request)
        status, body = answer
        return httpx.Response(status, json=body)

    @staticmethod
    def path_of(request: httpx.Request) -> str:
        raw = request.url.raw_path.decode("ascii").split("?", 1)[0]
        prefix = httpx.URL(COC_BASE).raw_path.decode("ascii")
        assert raw.startswith(prefix), raw
        return unquote(raw[len(prefix) :])

    def paths(self) -> list[str]:
        return [self.path_of(request) for request in self.requests]


# --------------------------------------------------------------------------- HTTP fixture


class Clock:
    def __init__(self, now: int) -> None:
        self.now = now

    def __call__(self) -> int:
        return self.now


@dataclasses.dataclass
class Village:
    client: TestClient
    data_dir: Path
    village_id: str
    coc: FakeCoc

    def url(self, path: str) -> str:
        return f"/api/villages/{self.village_id}{path}"


def ok(response: Any, *codes: int) -> Any:
    assert response.status_code in (codes or (200,)), response.text
    return response.json()


def error_code(response: Any, status: int) -> str:
    assert response.status_code == status, response.text
    code: str = response.json()["detail"]["code"]
    return code


def load(path: Path) -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return doc


def make_village(
    tmp_path: Path,
    *,
    routes: Mapping[str, Answer] | None = None,
    token: str | None = TOKEN,
    profile: Mapping[str, Any] = SLEEP_PROFILE,
    builder: bool = False,
    **overrides: Any,
) -> Village:
    now = BB_NOW if builder else NOW
    village_id = BB_VILLAGE if builder else VILLAGE
    coc = FakeCoc(routes if routes is not None else league30(now, village_id))
    settings = Settings(
        data_dir=tmp_path,
        frontend_dist=tmp_path / "no-dist",
        coc_token=token,
        coc_base_url=COC_BASE,
        **overrides,
    )
    client = TestClient(create_app(settings, clock=Clock(now), coc_transport=coc.transport))
    pack = load(BUILDER_PACK if builder else CRITICAL_PACK)
    export = load(BUILDER_EXPORT if builder else CRITICAL_EXPORT)
    if not builder:
        export["timestamp"] = NOW - HOUR
    ok(client.post("/api/gamedata/packs", json=pack), 200, 201)
    ok(client.put(f"/api/gamedata/packs/{pack['pack_id']}/active"))
    imported = ok(
        client.post(
            "/api/villages/import",
            content=json.dumps(export).encode("utf-8"),
            headers={"content-type": "application/json"},
        ),
        200,
        201,
    )
    assert imported["village_id"] == village_id
    ok(client.put(f"/api/villages/{village_id}/schedule", json=dict(profile)))
    assert coc.requests == []
    return Village(client, tmp_path, village_id, coc)


def put_prefs(v: Village, doc: Any, base: str | None = None) -> Any:
    params = {} if base is None else {"base": base}
    return v.client.put(v.url("/preferences"), params=params, json=doc)


def stored(doc: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in doc.items() if key != "detected_war_windows"}


def store_prefs(v: Village, doc: Mapping[str, Any], base: str | None = None) -> None:
    assert stored(ok(put_prefs(v, dict(doc), base))) == dict(doc)


def get_prefs(v: Village, base: str | None = None) -> dict[str, Any]:
    params = {} if base is None else {"base": base}
    doc: dict[str, Any] = ok(v.client.get(v.url("/preferences"), params=params))
    return doc


def post_plan(v: Village, body: Mapping[str, Any] = PLAN) -> dict[str, Any]:
    plan: dict[str, Any] = ok(v.client.post(v.url("/plans"), json=dict(body)), 201)
    return plan


def latest(v: Village, base: str | None = None) -> dict[str, Any]:
    params = {} if base is None else {"base": base}
    plan: dict[str, Any] = ok(v.client.get(v.url("/plans/latest"), params=params))
    return plan


def placed(plan: Mapping[str, Any]) -> list[tuple[str, str, int, int, int, str]]:
    return sorted(
        (a["task_id"], a["lane"], a["lane_slot"], a["start"], a["end"], a["status"])
        for a in plan["assignments"]
    )


def heroes(plan: Mapping[str, Any], data_id: int = HERO) -> list[dict[str, Any]]:
    return sorted(
        (a for a in plan["assignments"] if a["task_id"].startswith(f"{data_id}:")),
        key=lambda a: a["start"],
    )


def start_of(plan: Mapping[str, Any], task_id: str) -> int:
    found = [a["start"] for a in plan["assignments"] if a["task_id"] == task_id]
    assert len(found) == 1, (task_id, found)
    start: int = found[0]
    return start


def overlaps(start: int, end: int, blocked: Window) -> bool:
    return min(end, blocked[1]) > max(start, blocked[0])


def assert_heroes_clear(plan: Mapping[str, Any], windows: list[Window]) -> None:
    hero_rows = heroes(plan)
    assert hero_rows, "no hero upgrade planned: the check would be empty"
    for row in hero_rows:
        for blocked in windows:
            assert not overlaps(row["start"], row["end"], blocked), (row, blocked)


def detected(v: Village) -> list[tuple[int, int, str]]:
    rows = get_prefs(v).get("detected_war_windows", [])
    result = []
    for row in rows:
        assert set(row) == {"start", "end", "source", "label"}, row
        assert row["source"] in ("api", "estimated"), row
        assert isinstance(row["label"], str) and row["label"].strip(), row
        result.append((row["start"], row["end"], row["source"]))
    return sorted(result)


# --------------------------------------------------------------------------- the reference plan


def test_today_the_hero_starts_now(tmp_path: Path) -> None:
    v = make_village(tmp_path)
    plan = post_plan(v)
    assert start_of(plan, HERO_NEXT) == NOW
    assert overlaps(start_of(plan, HERO_NEXT), NOW + HOUR, LEAGUE30_WINDOW)
    assert v.coc.requests == []


# ------------------------------------------------------------------------- criterion 1: preferences


@pytest.mark.parametrize(
    "doc",
    [
        {"war_auto": True},
        {"war_auto": False},
        {"war_windows": [window(NOW, NOW + 30 * HOUR)]},
        {"war_windows": [window(NOW + 200 * HOUR, NOW + 210 * HOUR), window(NOW, NOW + 1)]},
        {
            "war_auto": True,
            "war_windows": [window(NOW, NOW + 30 * HOUR)],
            "strategy": "finish_th",
            "critical_path": True,
            "town_hall_skip_lanes": ["lab"],
            "farm_mode": "on_demand",
        },
    ],
    ids=["auto-on", "auto-off", "one-window", "two-windows", "with-other-keys"],
)
def test_put_stores_war_auto_and_war_windows(tmp_path: Path, doc: dict[str, Any]) -> None:
    v = make_village(tmp_path, token=None)
    store_prefs(v, doc)
    assert stored(get_prefs(v)) == doc
    assert stored(get_prefs(v, "home")) == doc


@pytest.mark.parametrize(
    "doc",
    [
        {"war_auto": "true"},
        {"war_auto": 1},
        {"war_auto": None},
        {"war_windows": [window(NOW, NOW)]},
        {"war_windows": [window(NOW + HOUR, NOW)]},
        {"war_windows": [window(NOW, NOW + HOUR), window(NOW + 2 * HOUR, NOW + HOUR)]},
        {"war_windows": [{"start": str(NOW), "end": NOW + HOUR}]},
        {"war_windows": [{"start": NOW}]},
        {"war_windows": window(NOW, NOW + HOUR)},
        {"war_windows": [[NOW, NOW + HOUR]]},
    ],
    ids=[
        "auto-string",
        "auto-int",
        "auto-null",
        "empty-window",
        "reversed-window",
        "second-reversed",
        "string-start",
        "no-end",
        "not-a-list",
        "pair-not-object",
    ],
)
def test_put_refuses_a_malformed_war_key_and_keeps_the_document(
    tmp_path: Path, doc: dict[str, Any]
) -> None:
    v = make_village(tmp_path, token=None)
    kept = {"war_windows": [window(NOW, NOW + HOUR)], "critical_path": True}
    store_prefs(v, kept)
    assert error_code(put_prefs(v, doc), 422) == "invalid_request"
    assert stored(get_prefs(v)) == kept


def test_the_war_keys_are_in_the_openapi_document(tmp_path: Path) -> None:
    v = make_village(tmp_path, token=None)
    document = ok(v.client.get("/openapi.json"))
    schemas = document["components"]["schemas"]

    def properties(schema: Mapping[str, Any]) -> set[str]:
        if "$ref" in schema:
            return properties(schemas[schema["$ref"].rsplit("/", 1)[-1]])
        names = set(schema.get("properties", {}))
        for key in ("allOf", "anyOf", "oneOf"):
            for part in schema.get(key, []):
                names |= properties(part)
        return names

    route = document["paths"]["/api/villages/{village_id}/preferences"]
    body = route["put"]["requestBody"]["content"]["application/json"]["schema"]
    answer = route["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert {"war_auto", "war_windows"} <= properties(body)
    assert {"war_auto", "war_windows", "detected_war_windows"} <= properties(answer)
    for name in properties(body) | properties(answer):
        assert "token" not in name.lower() and "jeton" not in name.lower(), name


@pytest.mark.parametrize(
    "strategy",
    [*STRATEGIES, "dt"],
)
def test_manual_windows_block_the_heroes_whatever_the_strategy(
    tmp_path: Path, strategy: str
) -> None:
    v = make_village(tmp_path, token=None)
    store_prefs(v, {"war_windows": [window(*LEAGUE30_WINDOW)]})
    body: dict[str, Any] = {**PLAN}
    if strategy == "dt":  # the real village's preferences
        body |= {"strategy": "finish_th", "critical_path": True, "town_hall_skip_lanes": ["lab"]}
    else:
        body["strategy"] = strategy
    if strategy == "custom_goal":
        body["goal"] = {"data_id": 9200001, "level": 2}
    plan = post_plan(v, body)
    assert_heroes_clear(plan, [LEAGUE30_WINDOW])
    assert start_of(plan, HERO_NEXT) == NOW + 32 * HOUR
    assert WARNING not in plan["warnings"]
    assert v.coc.requests == []


def test_manual_windows_add_to_the_war_cwl_windows_of_the_body(tmp_path: Path) -> None:
    v = make_village(tmp_path, token=None, profile=AWAKE_PROFILE)
    body_window = (NOW, NOW + 30 * HOUR)
    preference_window = (NOW + 200 * HOUR, NOW + 210 * HOUR)
    request = {**PLAN, "strategy": "war_cwl", "war_windows": [window(*body_window)]}

    body_only = post_plan(v, request)
    assert start_of(body_only, HERO_NEXT) == NOW + 30 * HOUR
    assert any(overlaps(a["start"], a["end"], preference_window) for a in heroes(body_only))

    store_prefs(v, {"war_windows": [window(*preference_window)]})
    both = post_plan(v, request)
    assert_heroes_clear(both, [body_window, preference_window])
    assert start_of(both, HERO_NEXT) == NOW + 30 * HOUR


def test_the_default_engine_keeps_the_heroes_out_of_the_manual_windows(tmp_path: Path) -> None:
    v = make_village(tmp_path, token=None, planner_overrides={"solver_max_time_s": 2.0})
    store_prefs(v, {"war_windows": [window(*LEAGUE30_WINDOW)]})
    plan = post_plan(v, {"farm_mode": "on_demand"})
    assert_heroes_clear(plan, [LEAGUE30_WINDOW])


def test_the_windows_stay_on_the_home_base(tmp_path: Path) -> None:
    v = make_village(tmp_path, builder=True, profile=AWAKE_PROFILE)
    body = {**PLAN, "base": "builder"}
    today = post_plan(v, body)
    blocked = (BB_NOW + 60 * HOUR, BB_NOW + 80 * HOUR)
    hero_rows = [a for a in today["assignments"] if a["task_id"] == BB_HERO_NEXT]
    assert hero_rows and overlaps(hero_rows[0]["start"], hero_rows[0]["end"], blocked)

    store_prefs(v, {"war_auto": True, "war_windows": [window(*blocked)]}, "home")
    with_home_windows = post_plan(v, body)
    assert placed(with_home_windows) == placed(today)
    assert WARNING not in with_home_windows["warnings"]

    answer = put_prefs(v, {"war_windows": [window(*blocked)]}, "builder")
    if answer.status_code == 422:
        assert error_code(answer, 422) == "invalid_request"
    else:
        assert stored(ok(answer)) == {"war_windows": [window(*blocked)]}
        with_builder_windows = post_plan(v, body)
        assert placed(with_builder_windows) == placed(today)
        assert WARNING not in with_builder_windows["warnings"]


# --------------------------------------------------------------------------- criterion 2: requests


def test_detection_reads_the_player_the_wars_and_the_league(tmp_path: Path) -> None:
    v = make_village(tmp_path, routes=league_with_estimates(NOW))
    store_prefs(v, {"war_auto": True})
    plan = post_plan(v)
    assert WARNING not in plan["warnings"]

    paths = v.coc.paths()
    assert paths, "no request reached the transport"
    assert paths[0] == player_path(VILLAGE)
    assert set(paths) <= set(v.coc.routes), paths
    expected = {CURRENTWAR, LEAGUEGROUP, *(war_path(tag) for tag in ESTIMATES_CLAN_WARS)}
    assert expected <= set(paths), paths
    assert war_path("#0") not in paths
    for request in v.coc.requests:
        assert request.method == "GET"
        assert request.headers.get("authorization") == f"Bearer {TOKEN}"
        assert "%23" in request.url.raw_path.decode("ascii")
        timeout = request.extensions.get("timeout")
        assert isinstance(timeout, dict), timeout
        for part in ("connect", "read", "write", "pool"):
            assert timeout.get(part) is not None and timeout[part] <= MAX_TIMEOUT_S, timeout


def test_each_war_at_preparation_or_at_war_gives_a_window_from_now(tmp_path: Path) -> None:
    v = make_village(tmp_path, routes=league_with_estimates(NOW))
    store_prefs(v, {"war_auto": True})
    post_plan(v)
    found = detected(v)
    api = [(start, end) for start, end, source in found if source == "api"]
    assert api == ESTIMATES_API


@pytest.mark.parametrize(
    ("state", "prep", "end", "expected"),
    [
        ("preparation", NOW + 900, NOW + 44 * HOUR, [(NOW + 900, NOW + 44 * HOUR)]),
        ("preparation", NOW - 2 * HOUR, NOW + 44 * HOUR, [(NOW, NOW + 44 * HOUR)]),
        ("inWar", NOW - 30 * HOUR, NOW + 10 * HOUR, [(NOW, NOW + 10 * HOUR)]),
        ("warEnded", NOW - 50 * HOUR, NOW - 2 * HOUR, []),
    ],
    ids=["preparation-later", "preparation", "in-war", "ended"],
)
def test_the_classic_war_gives_its_window(
    tmp_path: Path, state: str, prep: int, end: int, expected: list[Window]
) -> None:
    routes: dict[str, Answer] = {
        player_path(VILLAGE): (200, player(f"#{VILLAGE}")),
        CURRENTWAR: (200, war(state, prep, end - 24 * HOUR, end)),
        LEAGUEGROUP: (404, NOT_FOUND),
    }
    v = make_village(tmp_path, routes=routes, profile=AWAKE_PROFILE)
    store_prefs(v, {"war_auto": True})
    plan = post_plan(v)
    assert WARNING not in plan["warnings"]
    assert CURRENTWAR in v.coc.paths()
    assert detected(v) == [(start, stop, "api") for start, stop in expected]
    assert_heroes_clear(plan, expected)
    if expected:
        assert start_of(plan, HERO_NEXT) == expected[0][1]
    else:
        assert start_of(plan, HERO_NEXT) == NOW


def test_detection_runs_again_at_each_plan(tmp_path: Path) -> None:
    v = make_village(tmp_path)
    store_prefs(v, {"war_auto": True})
    first = post_plan(v)
    assert start_of(first, HERO_NEXT) == NOW + 32 * HOUR
    asked = v.coc.paths().count(player_path(VILLAGE))
    assert asked >= 1

    v.coc.routes = {player_path(VILLAGE): (200, player(f"#{VILLAGE}", clan=None))}
    second = post_plan(v)
    assert v.coc.paths().count(player_path(VILLAGE)) > asked
    assert start_of(second, HERO_NEXT) == NOW
    assert WARNING not in second["warnings"]


# --------------------------------------------------------------------------- criterion 3: estimates


def test_a_round_not_created_yet_is_estimated_from_the_previous_round(tmp_path: Path) -> None:
    v = make_village(tmp_path, routes=league_with_estimates(NOW))
    store_prefs(v, {"war_auto": True})
    post_plan(v)
    found = detected(v)
    estimated = sorted((end, start) for start, end, source in found if source == "estimated")
    assert [end for end, _ in estimated] == ESTIMATED_ENDS
    previous_ends = [NOW + 30 * HOUR, ESTIMATED_ENDS[0]]
    for (end, start), previous_end in zip(estimated, previous_ends, strict=True):
        assert NOW <= start <= previous_end, (start, end)
    assert len(found) == len(ESTIMATES_API) + len(ESTIMATED_ENDS)


def test_the_estimated_rounds_block_the_heroes_too(tmp_path: Path) -> None:
    v = make_village(tmp_path, routes=league_with_estimates(NOW))
    store_prefs(v, {"war_auto": True})
    plan = post_plan(v)
    windows = [(start, end) for start, end, _ in detected(v)]
    assert windows
    assert_heroes_clear(plan, windows)
    # [N, N + 78 h] is covered; N + 78 h is 14:00, asleep until 16:00.
    assert start_of(plan, HERO_NEXT) == NOW + 80 * HOUR


# --------------------------------------------------------------------------- criterion 4: failures


def answer(status: int, body: Any = None) -> Answer:
    return (status, body if body is not None else {"reason": "unknownException"})


def raises(error: type[httpx.TransportError]) -> Answer:
    def handle(request: httpx.Request) -> httpx.Response:
        raise error(f"timed out while sending {TOKEN}", request=request)

    return handle


FAILURES: dict[str, tuple[str, Answer]] = {
    "player-500": (player_path(VILLAGE), answer(500)),
    "player-403": (
        player_path(VILLAGE),
        answer(
            403,
            {"reason": "accessDenied", "message": f"Invalid authorization for token {TOKEN}"},
        ),
    ),
    "player-429": (player_path(VILLAGE), answer(429, {"reason": "requestThrottled"})),
    "player-timeout": (player_path(VILLAGE), raises(httpx.ReadTimeout)),
    "currentwar-503": (CURRENTWAR, answer(503, {"reason": "inMaintenance"})),
    "currentwar-connect-timeout": (CURRENTWAR, raises(httpx.ConnectTimeout)),
    "leaguegroup-500": (LEAGUEGROUP, answer(500)),
    "leaguegroup-timeout": (LEAGUEGROUP, raises(httpx.ReadTimeout)),
    "league-war-500": (war_path("#FICTIFWDEB"), answer(500)),
    "league-war-unreachable": (war_path("#FICTIFWDEB"), raises(httpx.ConnectError)),
}
MANUAL_ONLY = {"war_windows": [window(NOW + 200 * HOUR, NOW + 210 * HOUR)]}


def manual_only_plan(tmp_path: Path) -> dict[str, Any]:
    reference = make_village(tmp_path / "reference", token=None)
    store_prefs(reference, {"war_auto": False, **MANUAL_ONLY})
    plan = post_plan(reference)
    assert start_of(plan, HERO_NEXT) == NOW  # the league window is not there
    assert WARNING not in plan["warnings"]
    return plan


def assert_manual_only(plan: Mapping[str, Any], reference: Mapping[str, Any]) -> None:
    assert placed(plan) == placed(reference)


@pytest.mark.parametrize("failure", list(FAILURES))
def test_an_api_failure_plans_with_the_manual_windows_and_warns(
    tmp_path: Path, failure: str
) -> None:
    reference = manual_only_plan(tmp_path)
    path, failing = FAILURES[failure]
    routes = league30(NOW)
    routes[path] = failing
    v = make_village(tmp_path / "village", routes=routes)
    store_prefs(v, {"war_auto": True, **MANUAL_ONLY})
    plan = post_plan(v)
    assert v.coc.requests, "the detection was not attempted"
    assert WARNING in plan["warnings"]
    assert_manual_only(plan, reference)
    assert WARNING in latest(v)["warnings"]
    assert TOKEN not in json.dumps(plan) + json.dumps(get_prefs(v))


def test_without_a_token_nothing_is_requested_and_the_plan_warns(tmp_path: Path) -> None:
    reference = manual_only_plan(tmp_path)
    v = make_village(tmp_path / "village", token=None)
    store_prefs(v, {"war_auto": True, **MANUAL_ONLY})
    plan = post_plan(v)
    assert WARNING in plan["warnings"]
    assert_manual_only(plan, reference)
    assert WARNING in latest(v)["warnings"]
    get_prefs(v)
    assert v.coc.requests == []


@pytest.mark.parametrize(
    "routes",
    [
        {player_path(VILLAGE): (200, player(f"#{VILLAGE}", clan=None))},
        {
            player_path(VILLAGE): (200, player(f"#{VILLAGE}")),
            CURRENTWAR: (200, NOT_IN_WAR),
            LEAGUEGROUP: (404, NOT_FOUND),
        },
        {
            player_path(VILLAGE): (200, player(f"#{VILLAGE}")),
            CURRENTWAR: (200, NOT_IN_WAR),
            LEAGUEGROUP: (200, NOT_IN_WAR),
        },
    ],
    ids=["no-clan", "league-404", "league-not-in-war"],
)
def test_no_war_is_not_an_error(tmp_path: Path, routes: dict[str, Answer]) -> None:
    reference = manual_only_plan(tmp_path)
    v = make_village(tmp_path / "village", routes=routes)
    store_prefs(v, {"war_auto": True, **MANUAL_ONLY})
    plan = post_plan(v)
    assert WARNING not in plan["warnings"]
    assert_manual_only(plan, reference)
    assert detected(v) == []
    paths = v.coc.paths()
    assert paths and paths[0] == player_path(VILLAGE)
    if CURRENTWAR not in routes:  # a player without clan: nothing else to read
        assert set(paths) == {player_path(VILLAGE)}, paths


@pytest.mark.parametrize(
    "doc",
    [None, {}, {"war_auto": False}, {"war_auto": False, **MANUAL_ONLY}, MANUAL_ONLY],
    ids=["nothing-stored", "empty", "auto-off", "auto-off-windows", "windows-only"],
)
def test_without_war_auto_no_request_is_made(tmp_path: Path, doc: dict[str, Any] | None) -> None:
    v = make_village(tmp_path)
    if doc is not None:
        store_prefs(v, doc)
        get_prefs(v)
    plan = post_plan(v)
    post_plan(v, {"farm_mode": "on_demand", "engine": "rollout", "profile": "fast"})
    assert WARNING not in plan["warnings"]
    assert v.coc.requests == []


# ------------------------------------------------------------------------- criterion 5: league plan


def test_a_league_war_keeps_every_hero_upgrade_out_of_it(tmp_path: Path) -> None:
    v = make_village(tmp_path)
    store_prefs(v, {"war_auto": True})
    plan = post_plan(v)
    assert WARNING not in plan["warnings"]
    assert detected(v) == [(*LEAGUE30_WINDOW, "api")]
    assert {war_path(tag) for tag in LEAGUE30_CLAN_WARS} <= set(v.coc.paths())
    assert_heroes_clear(plan, [LEAGUE30_WINDOW])
    # The first hero level ready starts at the first accepted instant after N + 30 h (14:00,
    # asleep until 16:00).
    first = heroes(plan)[0]
    assert first["task_id"] == HERO_NEXT
    assert first["start"] == NOW + 32 * HOUR
    assert latest(v)["plan_id"] == plan["plan_id"]


@pytest.mark.parametrize("strategy", ["finish_th", "war_cwl", "heroes"])
def test_the_league_war_blocks_the_heroes_under_any_strategy(tmp_path: Path, strategy: str) -> None:
    v = make_village(tmp_path)
    store_prefs(
        v,
        {
            "war_auto": True,
            "strategy": strategy,
            "critical_path": True,
            "town_hall_skip_lanes": ["lab"],
        },
    )
    plan = post_plan(v)
    assert plan["strategy"] == strategy
    assert_heroes_clear(plan, [LEAGUE30_WINDOW])
    assert start_of(plan, HERO_NEXT) == NOW + 32 * HOUR


def test_detected_and_manual_windows_add_up(tmp_path: Path) -> None:
    v = make_village(tmp_path)
    store_prefs(v, {"war_auto": True, **MANUAL_ONLY})
    plan = post_plan(v)
    manual = (NOW + 200 * HOUR, NOW + 210 * HOUR)
    assert_heroes_clear(plan, [LEAGUE30_WINDOW, manual])
    assert start_of(plan, HERO_NEXT) == NOW + 32 * HOUR


# --------------------------------------------------------------------------- criterion 6: token


def test_the_token_appears_in_no_answer_log_or_stored_data(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    texts: list[str] = []
    cases: list[tuple[str, Answer | None]] = [
        ("ok", None),
        *((name, FAILURES[name][1]) for name in ("player-403", "player-timeout")),
        ("league-war-timeout", raises(httpx.ReadTimeout)),
    ]
    paths = {
        "player-403": player_path(VILLAGE),
        "player-timeout": player_path(VILLAGE),
        "league-war-timeout": war_path("#FICTIFWDEB"),
    }
    data_dirs = []
    for name, failing in cases:
        routes = league30(NOW)
        if failing is not None:
            routes[paths[name]] = failing
        v = make_village(tmp_path / name, routes=routes)
        data_dirs.append(v.data_dir)
        for response in (
            put_prefs(v, {"war_auto": True, **MANUAL_ONLY}),
            v.client.get(v.url("/preferences")),
            v.client.post(v.url("/plans"), json=PLAN),
            v.client.get(v.url("/plans/latest")),
            v.client.get(v.url("/journal")),
            v.client.get(v.url("/recommendations/now")),
            v.client.get(v.url("/state")),
            v.client.get(v.url("/preferences")),
        ):
            assert response.status_code < 500, response.text
            texts.append(response.text)
            texts.extend(f"{key}: {value}" for key, value in response.headers.items())
        assert v.coc.requests
        v.client.close()

    for text in texts:
        assert TOKEN not in text
    assert TOKEN not in caplog.text
    for record in caplog.records:
        assert TOKEN not in record.getMessage()
        assert TOKEN not in str(record.args)
    printed = capsys.readouterr()
    assert TOKEN not in printed.out
    assert TOKEN not in printed.err
    needle = TOKEN.encode("utf-8")
    for data_dir in data_dirs:
        files = [path for path in data_dir.rglob("*") if path.is_file()]
        assert files
        for path in files:
            assert needle not in path.read_bytes(), path
