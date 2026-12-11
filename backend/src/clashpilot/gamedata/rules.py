"""Typed reading of the pack rules (SPEC section 5, Règles). Pure module.

The key of a rule is the name of the item in `item_used` (E11) and `use_item` (E19). A key absent
from the pack, or a rule of the wrong shape, reads as "not supported": the readers answer None and
never guess a value (ADR-2).

- `book_*`: `{"kinds": [kind, ...]}` ends at once a started job of one of these kinds.
- `builder_potion` and `research_potion`: `{"duration_multiplier", "duration_s"}` speed up the
  jobs running on the `builder` and `lab` lanes.
- `gem_finish`: read by E19 only.

Any other key (a rune or a helper upgrade of an older pack, for instance) is pack data that no
reader recognises: the plan reads no resource (T06, T07).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from clashpilot.gamedata.pack import GamePack, Kind

BOOK_PREFIX = "book_"
POTION_LANES = {"builder_potion": "builder", "research_potion": "lab"}
GEM_FINISH = "gem_finish"


@dataclass(frozen=True)
class BookRule:
    item: str
    kinds: frozenset[str]


@dataclass(frozen=True)
class PotionRule:
    item: str
    lane: str
    duration_multiplier: int
    duration_s: int

    def end_after(self, at: int, end: int) -> int:
        """End of a job running at `at` until `end` once the potion acts from `at` (SPEC 5).

        With `r` seconds left, `m` the multiplier and `D` the duration: `at + ceil(r / m)` if
        `r <= D * m`, else `end - D * (m - 1)`.
        """
        left = end - at
        if left <= 0:
            return end
        m, d = self.duration_multiplier, self.duration_s
        if left <= d * m:
            return at + math.ceil(left / m)
        return end - d * (m - 1)


ItemRule = BookRule | PotionRule


@dataclass(frozen=True)
class GemRate:
    up_to_s: int
    gems: int


@dataclass(frozen=True)
class GemFinishRule:
    rates: tuple[GemRate, ...]  # by increasing `up_to_s`


class _Shape(BaseModel):
    # `source` and any later field are allowed; the fields read here must have their exact type.
    model_config = ConfigDict(extra="ignore", strict=True, frozen=True)


class _Book(_Shape):
    kinds: list[Kind] = Field(min_length=1)


class _Potion(_Shape):
    duration_multiplier: int = Field(ge=1)
    duration_s: int = Field(ge=1)


class _Rate(_Shape):
    up_to_s: int = Field(ge=1)
    gems: int = Field(ge=0)


class _GemFinish(_Shape):
    rates: list[_Rate] = Field(min_length=1)


def _raw(pack: GamePack, key: str) -> dict[str, Any] | None:
    return pack.data.rules.get(key)


def item_rule(pack: GamePack, item: str) -> ItemRule | None:
    """The rule of a book or potion named `item`, or None when not supported."""
    raw = _raw(pack, item)
    if raw is None:
        return None
    try:
        if item.startswith(BOOK_PREFIX):
            book = _Book.model_validate(raw)
            return BookRule(item, frozenset(book.kinds))
        if item in POTION_LANES:
            potion = _Potion.model_validate(raw)
            return PotionRule(
                item, POTION_LANES[item], potion.duration_multiplier, potion.duration_s
            )
    except ValidationError:
        return None
    return None


def gem_finish_rule(pack: GamePack) -> GemFinishRule | None:
    raw = _raw(pack, GEM_FINISH)
    if raw is None:
        return None
    try:
        rule = _GemFinish.model_validate(raw)
    except ValidationError:
        return None
    rates = sorted((GemRate(rate.up_to_s, rate.gems) for rate in rule.rates), key=_up_to)
    return GemFinishRule(tuple(rates))


def _up_to(rate: GemRate) -> int:
    return rate.up_to_s
