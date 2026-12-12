"""The state of a village as read from one export."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Village = Literal["home", "builder"]


@dataclass(frozen=True)
class SnapshotItem:
    """One entry of the export: `count` identical instances of `data_id`.

    `level` is None when the entry has none, as defense entries made of modules. Those are kept
    untouched in `raw` and are not planned.
    """

    data_id: int
    level: int | None
    count: int
    section: str
    village: Village
    raw: Any = None


@dataclass(frozen=True)
class RunningJob:
    """An upgrade in progress on one instance, ending at the absolute epoch `finish_at`."""

    data_id: int
    finish_at: int
    to_level: int
    section: str
    village: Village
    extra: bool = False
    helper: bool = False


@dataclass(frozen=True)
class VillageSnapshot:
    """A parsed export. `tag` is uppercase without `#`; `format_version` names its adapter.

    `boosts` holds the boosts running at `exported_at`: export key -> seconds left.
    """

    tag: str
    exported_at: int
    imported_at: int
    items: tuple[SnapshotItem, ...] = ()
    running: tuple[RunningJob, ...] = ()
    unknown_sections: Mapping[str, Any] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    format_version: str = ""
    boosts: Mapping[str, int] = field(default_factory=dict)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class ManualEvent(_Strict):
    """A duration bonus active on one lane of `base` between `start` and `end`: a task started
    then lasts `duration_pct` percent of its duration (100 = no effect)."""

    label: str
    start: int
    end: int
    lane: str
    duration_pct: int = Field(ge=0)
    base: Village = "home"


class GoldPass(_Strict):
    """The gold pass: percent of the duration of a task started before `end` (epoch seconds) on
    the builder and the lab lanes, in both villages (100 = no effect). Duration only, ADR-T6."""

    builder_duration_pct: int = Field(ge=1, le=100)
    lab_duration_pct: int = Field(ge=1, le=100)
    end: int = Field(gt=0)


class ManualState(_Strict):
    """What neither the export nor the official API give and the player types in.

    `builders_total` counts the builders of the home village, `builder_base_builders` those of the
    builder base; None is unknown, never 0.
    """

    builders_total: int | None = Field(default=None, ge=0)
    builder_base_builders: int | None = Field(default=None, ge=0)
    magic_items: dict[str, int] = Field(default_factory=dict)
    events: list[ManualEvent] = Field(default_factory=list)
    gold_pass: GoldPass | None = None
