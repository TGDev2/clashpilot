"""War windows read from the official API answers (E39, ADR-G1). Pure: no I/O, no clock.

A hero stays available for the whole of a war: a war in preparation or at war blocks the heroes
over `[max(now, preparationStartTime), endTime]`. A league round not created yet (its war tags are
`"#0"`) is estimated to end 24 h after the clan's previous round, and to start with that previous
round's battle day (its own preparation), never before now.
"""

from __future__ import annotations

import datetime
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

DAY = 86400
ACTIVE_STATES = frozenset({"preparation", "inWar"})
TIME_FORMAT = "%Y%m%dT%H%M%S.%fZ"  # e.g. 20261203T170000.000Z

Source = Literal["api", "estimated"]
API: Source = "api"
ESTIMATED: Source = "estimated"

CLASSIC_LABEL = "Guerre de clans"


@dataclass(frozen=True)
class DetectedWindow:
    """A war during which no hero upgrade may run, UTC epochs."""

    start: int
    end: int
    source: Source
    label: str


# One league round as the detection read it: the clan's war of that round, `None` for a round
# not created yet, an empty mapping when the round exists but holds no war of the clan.
LeagueRound = Mapping[str, Any] | None


def parse_time(value: Any) -> int | None:
    """The epoch of an official API date, None when it is absent or malformed."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.datetime.strptime(value, TIME_FORMAT)
    except ValueError:
        return None
    return int(moment.replace(tzinfo=datetime.UTC).timestamp())


def league_label(round_number: int) -> str:
    return f"Ligue de guerre de clans, manche {round_number}"


def _window(war: Mapping[str, Any], now: int, label: str) -> DetectedWindow | None:
    if war.get("state") not in ACTIVE_STATES:
        return None
    prep = parse_time(war.get("preparationStartTime"))
    end = parse_time(war.get("endTime"))
    if prep is None or end is None:
        return None
    start = max(now, prep)
    return DetectedWindow(start, end, API, label) if end > start else None


def war_windows(
    current_war: Mapping[str, Any] | None, rounds: Sequence[LeagueRound], now: int
) -> tuple[DetectedWindow, ...]:
    """The windows of the classic war and of the league rounds, in that order."""
    found: list[DetectedWindow] = []
    if current_war is not None:
        classic = _window(current_war, now, CLASSIC_LABEL)
        if classic is not None:
            found.append(classic)
    previous_end: int | None = None
    for number, war in enumerate(rounds, start=1):
        label = league_label(number)
        if war is None:
            if previous_end is None:
                continue
            end = previous_end + DAY
            start = max(now, previous_end - DAY)
            if end > start:
                found.append(DetectedWindow(start, end, ESTIMATED, f"{label} (estimée)"))
            previous_end = end
            continue
        previous_end = parse_time(war.get("endTime")) if war else None
        window = _window(war, now, label) if war else None
        if window is not None:
            found.append(window)
    return tuple(found)
