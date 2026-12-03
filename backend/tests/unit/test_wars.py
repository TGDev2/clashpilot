"""Unit tests of the war windows (planning/wars.py) and of their reading (fetch_wars)."""

from __future__ import annotations

import datetime
from collections.abc import Iterator
from typing import Any
from urllib.parse import unquote

import httpx
import pytest

from clashpilot.ingest.official_api import WarDetectionError, fetch_wars
from clashpilot.planning.wars import API, DAY, ESTIMATED, parse_time, war_windows

HOUR = 3600
NOW = 1_795_766_400  # 2026-11-27T08:00:00Z
CLAN = "#FICTIFCLAN"
BASE = "https://coc.fictif.example/v1"


def stamp(epoch: int) -> str:
    return datetime.datetime.fromtimestamp(epoch, datetime.UTC).strftime("%Y%m%dT%H%M%S.000Z")


def war(state: str, prep: int, end: int, *, clan: str = CLAN) -> dict[str, Any]:
    return {
        "state": state,
        "preparationStartTime": stamp(prep),
        "startTime": stamp(end - DAY),
        "endTime": stamp(end),
        "clan": {"tag": clan},
        "opponent": {"tag": "#FICTIFRIVAL"},
    }


# --------------------------------------------------------------------------- pure windows


def test_parse_time_reads_the_api_format_and_refuses_anything_else() -> None:
    assert parse_time("20261127T080000.000Z") == NOW
    assert parse_time("2026-11-27T08:00:00Z") is None
    assert parse_time(None) is None
    assert parse_time(NOW) is None


def test_a_war_without_readable_dates_gives_no_window() -> None:
    broken = {"state": "inWar", "preparationStartTime": "soon", "endTime": stamp(NOW + HOUR)}
    assert war_windows(broken, [], NOW) == ()


def test_a_war_ending_now_gives_no_window() -> None:
    assert war_windows(war("inWar", NOW - DAY, NOW), [], NOW) == ()


def test_an_estimate_needs_a_known_previous_round() -> None:
    # A first round not created yet, or one after a round without war of the clan: no estimate.
    assert war_windows(None, [None, {}, None], NOW) == ()


def test_an_estimate_after_an_ended_round_is_dropped_when_it_ended_too() -> None:
    ended = war("warEnded", NOW - 3 * DAY, NOW - 2 * DAY)
    assert war_windows(None, [ended, None], NOW) == ()
    found = war_windows(None, [ended, None, None, None], NOW)
    # Round 2 ended at N - 1 day, round 3 at N, round 4 at N + 1 day: only round 4 remains.
    assert [(w.start, w.end, w.source) for w in found] == [(NOW, NOW + DAY, ESTIMATED)]
    assert found[0].label.endswith("4 (estimée)")


def test_classic_and_league_windows_keep_their_labels() -> None:
    found = war_windows(
        war("preparation", NOW - HOUR, NOW + DAY), [war("inWar", NOW - DAY, NOW + HOUR)], NOW
    )
    assert [(w.start, w.end, w.source) for w in found] == [
        (NOW, NOW + DAY, API),
        (NOW, NOW + HOUR, API),
    ]
    assert found[0].label != found[1].label


# --------------------------------------------------------------------------- reading


class Fake:
    def __init__(self, routes: dict[str, httpx.Response]) -> None:
        self.routes = routes
        self.paths: list[str] = []
        self.transport = httpx.MockTransport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = unquote(request.url.raw_path.decode("ascii"))[len("/v1") :]
        self.paths.append(path)
        return self.routes.get(path, httpx.Response(404, json={"reason": "notFound"}))


def player(clan: str | None = CLAN) -> httpx.Response:
    body: dict[str, Any] = {"tag": "#FICTIFJOUEUR"}
    if clan is not None:
        body["clan"] = {"tag": clan}
    return httpx.Response(200, json=body)


def league(*rounds: list[str]) -> httpx.Response:
    body = {"state": "inWar", "rounds": [{"warTags": tags} for tags in rounds]}
    return httpx.Response(200, json=body)


def routes() -> dict[str, httpx.Response]:
    return {
        "/players/#FICTIFJOUEUR": player(),
        f"/clans/{CLAN}/currentwar": httpx.Response(200, json={"state": "notInWar"}),
    }


def test_a_partly_created_round_without_the_clan_is_still_estimated() -> None:
    table = routes()
    table[f"/clans/{CLAN}/currentwar/leaguegroup"] = league(["#FICTIFWA", "#0"])
    table["/clanwarleagues/wars/#FICTIFWA"] = httpx.Response(
        200, json=war("inWar", NOW, NOW + DAY, clan="#FICTIFAUTRE")
    )
    fake = Fake(table)
    answers = fetch_wars(BASE, "jeton", "FICTIFJOUEUR", fake.transport)
    assert answers.rounds == (None,)
    assert "/clanwarleagues/wars/#0" not in fake.paths


def test_a_round_is_read_until_the_clan_s_war_is_found() -> None:
    table = routes()
    table[f"/clans/{CLAN}/currentwar/leaguegroup"] = league(["#FICTIFWA", "#FICTIFWB"])
    ours = war("inWar", NOW, NOW + DAY)
    table["/clanwarleagues/wars/#FICTIFWA"] = httpx.Response(200, json=ours)
    fake = Fake(table)
    answers = fetch_wars(BASE, "jeton", "FICTIFJOUEUR", fake.transport)
    assert answers.rounds == (ours,)
    assert "/clanwarleagues/wars/#FICTIFWB" not in fake.paths


def test_an_ended_league_group_gives_no_round() -> None:
    table = routes()
    table[f"/clans/{CLAN}/currentwar/leaguegroup"] = httpx.Response(
        200, json={"state": "ended", "rounds": [{"warTags": ["#0"]}]}
    )
    answers = fetch_wars(BASE, "jeton", "FICTIFJOUEUR", Fake(table).transport)
    assert answers.rounds == ()


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(200, text="not json"),
        httpx.Response(200, json=["a", "list"]),
        httpx.Response(403, json={"reason": "accessDenied"}),
    ],
    ids=["not-json", "not-an-object", "forbidden"],
)
def test_an_unexpected_answer_is_a_detection_error(answer: httpx.Response) -> None:
    table = routes()
    table[f"/clans/{CLAN}/currentwar"] = answer
    with pytest.raises(WarDetectionError):
        fetch_wars(BASE, "jeton", "FICTIFJOUEUR", Fake(table).transport)


def test_the_reading_stops_once_its_budget_is_spent() -> None:
    table = routes()
    table[f"/clans/{CLAN}/currentwar/leaguegroup"] = league(["#FICTIFWA"])
    fake = Fake(table)
    ticks: Iterator[float] = iter([0.0, 1.0, 2.0, 9.0, 10.0])
    with pytest.raises(WarDetectionError):
        fetch_wars(
            BASE,
            "jeton",
            "FICTIFJOUEUR",
            fake.transport,
            budget_s=8.0,
            monotonic=lambda: next(ticks),
        )
    # The deadline is set at 0 s; the player and the classic war are read, the league is not.
    assert fake.paths == ["/players/#FICTIFJOUEUR", f"/clans/{CLAN}/currentwar"]
