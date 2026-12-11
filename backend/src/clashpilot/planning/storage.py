"""Storage capacity of a village and the levels it cannot hold (SPEC 4.1, 4.2). Pure module.

The only module of the engine that reads the price of a level. `capacities` sums the
`pack.data.storage` rows of the storages the village owns, at their finished level;
`exceeds_storage` tells whether a level asks more of a resource than that capacity. The compiler
leaves such a level out with the reason `exceeds_storage`: no engine ever sees a price.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping

from clashpilot.gamedata.pack import GamePack, LevelRow
from clashpilot.ingest.state import RunningJob, Village, VillageSnapshot


def _finished_levels(
    pack: GamePack, snapshot: VillageSnapshot, village: Village, now: int
) -> dict[int, list[int]]:
    """The finished level of each instance of each item of `village`.

    A job of the export takes the instance one level below its `to_level` (earliest end first, as
    the compiler matches them) and has finished it once `finish_at <= now`.
    """
    levels: dict[int, list[int]] = defaultdict(list)
    for entry in snapshot.items:
        known = pack.item(entry.data_id)
        if (
            entry.village != village
            or entry.level is None
            or known is None
            or known.village != village
        ):
            continue
        levels[entry.data_id] += [entry.level] * entry.count
    jobs: dict[int, list[RunningJob]] = defaultdict(list)
    for job in snapshot.running:
        if job.village == village and job.data_id in levels:
            jobs[job.data_id].append(job)

    finished: dict[int, list[int]] = {}
    for data_id in sorted(levels):
        free = sorted(levels[data_id])
        reached: list[int] = []
        for job in sorted(jobs[data_id], key=lambda j: (j.finish_at, j.to_level)):
            if job.to_level - 1 not in free:
                continue  # a job that matches no instance of the export
            free.remove(job.to_level - 1)
            reached.append(job.to_level if job.finish_at <= now else job.to_level - 1)
        finished[data_id] = reached + free
    return finished


def capacities(
    pack: GamePack, snapshot: VillageSnapshot, village: Village, now: int
) -> dict[str, int]:
    """Capacity of each resource in `village`: the sum of the `pack.data.storage` rows of the
    storages it owns, each at its finished level (a job of the export ended by `now` counts at its
    new level)."""
    rows: dict[tuple[int, int], list[tuple[str, int]]] = defaultdict(list)
    for entry in pack.data.storage:
        rows[(entry.data_id, entry.level)].append((entry.resource, entry.capacity))
    caps: dict[str, int] = defaultdict(int)
    for data_id, levels in _finished_levels(pack, snapshot, village, now).items():
        for level in levels:
            for resource, amount in rows.get((data_id, level), []):
                caps[resource] += amount
    return dict(caps)


def exceeds_storage(row: LevelRow, caps: Mapping[str, int]) -> bool:
    """Does the level of `row` ask more of a stored resource than the village holds? A resource
    without storage (gems, ores) is never compared."""
    return any(
        resource in caps and amount > caps[resource] for resource, amount in row.cost.items()
    )
