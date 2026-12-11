"""Generator of the ten fictional bench scenarios (SPEC 4.6, ADR-2: no real game data).

`python -m planbench generate` rewrites `backend/planbench/scenarios/<id>/` from fixed seeds; the
generated files are versioned and never change during the work, their fingerprint is recorded with
every measure. Costs are 1 and storage capacities huge, so nothing economic constrains a plan; no
wall is generated. `tasks` counts the levels the compiled problem holds (current town hall + 1).
"""

from __future__ import annotations

import datetime
import json
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from planbench.scenarios import SCENARIOS_DIR

CLOCK = int(datetime.datetime(2026, 12, 7, 6, 0, tzinfo=datetime.UTC).timestamp())
HOUR = 3600
DAY = 24 * HOUR
CAPACITY = 1_000_000_000
TZ = "Europe/Paris"


@dataclass(frozen=True)
class Spec:
    id: str
    village: str  # home or builder
    tasks: int
    builders: int
    town_hall: int  # current level; the pack holds the next one
    mode: str  # strict or progress
    goal: str = "all"
    horizon_days: int = 90
    lab_share: float = 0.2
    heroes: int = 1
    work: bool = False
    request: dict[str, Any] = field(default_factory=dict)


SPECS = (
    Spec("home-small-progress", "home", 24, 2, 4, "progress", horizon_days=60),
    Spec("home-small-strict", "home", 24, 2, 4, "strict", horizon_days=60),
    Spec(
        "home-medium-th-strict",
        "home",
        110,
        4,
        7,
        "strict",
        goal="town_hall",
        work=True,
        request={"strategy": "finish_th", "critical_path": True},
    ),
    Spec("home-large-strict", "home", 300, 5, 9, "strict", goal="town_hall", work=True),
    Spec("home-xlarge-progress", "home", 400, 6, 10, "progress", horizon_days=120, work=True),
    Spec("home-events-strict", "home", 60, 3, 6, "strict"),
    Spec("home-war-cwl", "home", 60, 4, 6, "progress", heroes=3),
    Spec("home-magic-items", "home", 50, 3, 5, "progress"),
    Spec("builder-small-strict", "builder", 24, 2, 4, "strict", horizon_days=60),
    Spec("builder-medium-progress", "builder", 90, 3, 6, "progress", goal="town_hall"),
)


@dataclass(frozen=True)
class _Ids:
    town_hall: int
    hut: int
    lab: int
    storages: tuple[tuple[int, str], ...]
    defense: int
    hero: int
    troop: int
    trap: int
    resource: str
    lab_resource: str
    buildings: str
    units: str
    heroes: str


HOME = _Ids(
    7100001,
    7100002,
    7100003,
    ((7100004, "gold"), (7100005, "elixir")),
    7100100,
    7100200,
    7100300,
    7100400,
    "gold",
    "elixir",
    "buildings",
    "units",
    "heroes",
)
BUILDER = _Ids(
    7200001,
    7200002,
    7200003,
    ((7200004, "builder_gold"), (7200005, "builder_elixir")),
    7200100,
    7200200,
    7200300,
    7200400,
    "builder_gold",
    "builder_elixir",
    "buildings2",
    "units2",
    "heroes2",
)


class _Builder:
    """Accumulates the items, level rows and export entries of one scenario."""

    def __init__(self, spec: Spec, ids: _Ids, rng: random.Random) -> None:
        self.spec, self.ids, self.rng = spec, ids, rng
        self.items: list[dict[str, Any]] = []
        self.levels: list[dict[str, Any]] = []
        self.storage: list[dict[str, Any]] = []
        self.export: dict[str, list[dict[str, Any]]] = {}
        self.tasks = 0
        self.running = 0

    @property
    def target(self) -> int:
        return self.spec.town_hall + 1

    def item(
        self,
        data_id: int,
        name: str,
        kind: str,
        lane: str,
        category: str,
        tags: list[str],
        counts: dict[str, int],
    ) -> None:
        self.items.append(
            {
                "data_id": data_id,
                "name": name,
                "kind": kind,
                "village": self.spec.village,
                "lane": lane,
                "category": category,
                "tags": tags,
                "max_count_by_th": counts,
            }
        )

    def level(
        self,
        data_id: int,
        level: int,
        duration_s: int,
        resource: str,
        requires: list[tuple[int, int]],
    ) -> None:
        self.levels.append(
            {
                "data_id": data_id,
                "level": level,
                "duration_s": duration_s,
                "cost": {resource: 1},
                "requires": [{"data_id": d, "level": lv} for d, lv in requires if lv >= 1],
                "source": "s1",
            }
        )

    def owned(self, section: str, data_id: int, level: int, timer: int | None = None) -> None:
        entry: dict[str, Any] = {"data": data_id, "lvl": level}
        if timer is not None:
            entry["timer"] = timer
            self.running += 1
        self.export.setdefault(section, []).append(entry)

    def needs(self, level: int, top: int) -> int:
        """Town hall level a level needs: the target for the top two, the current one below."""
        return self.target if level > top - 2 else min(self.spec.town_hall, 1 + level // 2)


def _build(spec: Spec) -> tuple[_Builder, dict[str, Any]]:
    ids = HOME if spec.village == "home" else BUILDER
    rng = random.Random(f"planbench:{spec.id}")
    b = _Builder(spec, ids, rng)
    th = spec.town_hall

    # Town hall: one task, current -> target.
    b.item(
        ids.town_hall, "Beffroi fictif", "building", "builder", "town_hall", ["town_hall"], {"1": 1}
    )
    for level in range(1, b.target + 1):
        b.level(ids.town_hall, level, (6 + 6 * level) * HOUR, ids.resource, [])
    b.owned(ids.buildings, ids.town_hall, th)
    b.tasks += 1

    # Builder huts (no lane) and storages at their last level, huge capacity.
    if spec.village == "home":
        b.item(
            ids.hut,
            "Cabane fictive",
            "building",
            "none",
            "builder_hut",
            ["builder_hut"],
            {"1": spec.builders},
        )
        b.level(ids.hut, 1, 60, ids.resource, [])
        for _ in range(spec.builders):
            b.owned(ids.buildings, ids.hut, 1)
    for data_id, resource in ids.storages:
        b.item(
            data_id,
            f"Coffre fictif {resource}",
            "building",
            "builder",
            "resource_storage",
            ["storage"],
            {"1": 1},
        )
        b.level(data_id, 1, HOUR, ids.resource, [])
        b.storage.append(
            {
                "data_id": data_id,
                "level": 1,
                "resource": resource,
                "capacity": CAPACITY,
                "source": "s1",
            }
        )
        b.owned(ids.buildings, data_id, 1)

    # Laboratory (builder lane) and the troops it researches (lab lane).
    lab_tasks = max(4, round(spec.tasks * spec.lab_share))
    lab_top = 4 + th // 2
    lab_now = max(1, lab_top - 3)
    b.item(ids.lab, "Atelier fictif", "building", "builder", "laboratory", ["laboratory"], {"1": 1})
    for level in range(1, lab_top + 1):
        b.level(
            ids.lab,
            level,
            (4 + 4 * level) * HOUR,
            ids.resource,
            [(ids.town_hall, b.needs(level, lab_top))],
        )
    b.owned(ids.buildings, ids.lab, lab_now)
    b.tasks += lab_top - lab_now
    budget = lab_tasks - (lab_top - lab_now)
    index = 0
    while budget > 0:
        data_id = ids.troop + index
        top = min(budget + 1, rng.randint(3, 6))
        b.item(data_id, f"Recrue fictive {index + 1}", "troop", "lab", "troop", [], {"1": 1})
        for level in range(1, top + 1):
            lab_level = min(lab_top, max(1, round(level * lab_top / top)))
            b.level(
                data_id, level, rng.randint(2, 8) * HOUR, ids.lab_resource, [(ids.lab, lab_level)]
            )
        b.owned(ids.units, data_id, 1)
        b.tasks += top - 1
        budget -= top - 1
        index += 1

    # Heroes (builder lane, tag hero).
    for index in range(spec.heroes):
        data_id = ids.hero + index
        top = rng.randint(5, 8)
        now_level = rng.randint(1, 3)
        b.item(
            data_id, f"Champion fictif {index + 1}", "hero", "builder", "hero", ["hero"], {"1": 1}
        )
        for level in range(1, top + 1):
            b.level(
                data_id,
                level,
                (2 + 2 * level) * HOUR,
                ids.resource,
                [(ids.town_hall, b.needs(level, top))],
            )
        b.owned(ids.heroes, data_id, now_level)
        b.tasks += top - now_level

    # Defenses: several instances, one more unlocked by the target town hall on some.
    index = 0
    while spec.tasks - b.tasks > 12:
        data_id = ids.defense + index
        top = rng.randint(4, 7)
        count = rng.randint(1, 3)
        unlock = rng.random() < 0.3
        counts = {"1": count, str(b.target): count + 1} if unlock else {"1": count}
        b.item(
            data_id, f"Tourelle fictive {index + 1}", "building", "builder", "defense", [], counts
        )
        for level in range(1, top + 1):
            hours = rng.randint(1, 4) * level
            b.level(
                data_id,
                level,
                min(3 * DAY, hours * HOUR // 2 * 2),
                ids.resource,
                [(ids.town_hall, b.needs(level, top))],
            )
        for instance in range(count):
            now_level = rng.randint(1, top - 2)
            timer = 2 * HOUR if index == 0 and instance == 0 else None
            b.owned(ids.buildings, data_id, now_level, timer)
            b.tasks += top - now_level - (1 if timer is not None else 0)
        if unlock:
            b.tasks += top
        index += 1

    # Single-instance traps fill the count exactly.
    index = 0
    while b.tasks < spec.tasks:
        data_id = ids.trap + index
        todo = min(spec.tasks - b.tasks, 8)
        top = todo + 1
        b.item(data_id, f"Piège fictif {index + 1}", "trap", "builder", "trap", [], {"1": 1})
        for level in range(1, top + 1):
            b.level(
                data_id,
                level,
                rng.randint(1, 6) * HOUR,
                ids.resource,
                [(ids.town_hall, min(th, level))],
            )
        b.owned(ids.buildings, data_id, 1)
        b.tasks += todo
        index += 1

    pack = {
        "schema_version": 1,
        "pack_id": f"planbench-{spec.id}",
        "game_version": "bench-1",
        "as_of": "2026-12-01",
        "fictional": True,
        "sources": [{"id": "s1", "label": "Banc fictif", "retrieved_at": "2026-12-01"}],
        "items": b.items,
        "levels": b.levels,
        "storage": b.storage,
        "rules": RULES if spec.village == "home" else {},
    }
    return b, pack


RULES: dict[str, dict[str, Any]] = {
    "builder_potion": {"duration_multiplier": 4, "duration_s": HOUR, "source": "s1"},
    "research_potion": {"duration_multiplier": 4, "duration_s": HOUR, "source": "s1"},
    "book_of_building": {"kinds": ["building"], "source": "s1"},
}


def _schedule(spec: Spec) -> dict[str, Any]:
    weekly: list[dict[str, Any]] = [
        {"weekday": None, "start": "23:00", "end": "07:00", "kind": "sleep"}
    ]
    if spec.work:
        weekly += [
            {"weekday": day, "start": "09:00", "end": "17:30", "kind": "work"} for day in range(5)
        ]
    return {
        "tz": TZ,
        "weekly": weekly,
        "exceptions": [],
        "policy": {"mode": spec.mode, "tolerance_minutes": 0, "max_logins_per_day": None},
    }


def scenario_files(spec: Spec) -> dict[str, Any]:
    b, pack = _build(spec)
    ids = HOME if spec.village == "home" else BUILDER
    export: dict[str, Any] = {"tag": "#BANC" + str(SPECS.index(spec)), "timestamp": CLOCK - HOUR}
    export.update(b.export)
    manual: dict[str, Any] = (
        {"builders_total": spec.builders}
        if spec.village == "home"
        else {"builder_base_builders": spec.builders}
    )
    request: dict[str, Any] = {"horizon_days": spec.horizon_days, **spec.request}
    steps: list[dict[str, Any]] = []
    if spec.id == "home-events-strict":
        export["boosts"] = {"builder_boost": 1800}
        manual["events"] = [
            {
                "label": "Événement fictif",
                "start": CLOCK + DAY,
                "end": CLOCK + 4 * DAY,
                "lane": "builder",
                "duration_pct": 80,
                "base": "home",
            }
        ]
    if spec.id == "home-war-cwl":
        request["strategy"] = "war_cwl"
        request["war_windows"] = [
            {"start": CLOCK + 2 * DAY, "end": CLOCK + 3 * DAY},
            {"start": CLOCK + 9 * DAY, "end": CLOCK + 10 * DAY},
        ]
    if spec.id == "home-magic-items":
        manual["magic_items"] = {"builder_potion": 2, "book_of_building": 1}
        steps = [
            {"event": {"type": "item_used", "item": "builder_potion"}},
            {"compare": {"item": "book_of_building"}},
        ]
    if spec.village == "builder":
        request["base"] = "builder"
    scenario: dict[str, Any] = {
        "id": spec.id,
        "village": spec.village,
        "lanes": {"builder": spec.builders, "lab": 1},
        "goal": spec.goal,
        "target": f"{ids.town_hall}:0:{spec.town_hall + 1}" if spec.goal == "town_hall" else None,
        "clock": CLOCK,
        "tasks": b.tasks,
        "running_jobs": b.running,
        "steps": steps,
    }
    return {
        "scenario": scenario,
        "pack": pack,
        "export": export,
        "manual": manual,
        "schedule": _schedule(spec),
        "request": request,
    }


def write_all(root: Path = SCENARIOS_DIR) -> list[Path]:
    written = []
    for spec in SPECS:
        folder = root / spec.id
        folder.mkdir(parents=True, exist_ok=True)
        for name, doc in scenario_files(spec).items():
            path = folder / f"{name}.json"
            text = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
            path.write_bytes(text.encode("utf-8"))
            written.append(path)
    return written
