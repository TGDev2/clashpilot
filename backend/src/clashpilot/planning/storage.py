"""Storage capacity of a village and the storage upgrades a level waits for (SPEC 4.2, ADR-T2).
Pure module.

The only module of the engine that reads the price of a level. `capacities` sums the
`pack.data.storage` rows of the storages the village owns, at their finished level.
`storage_prerequisites` gives each level whose cost exceeds that capacity the storage upgrades
that make it possible, chosen greedily: while the capacity reached is below the cost, the
available upgrade (next level of an owned storage, a task of the problem or a running job) of
largest capacity gain, then the shortest, then the smallest task id. A storage only gains
capacity level by level, so its highest chosen level is the one required: the lower ones are
already its own prerequisites. A level no set reaches gets `None` and the compiler leaves it
out with the reason `exceeds_storage`. No engine ever sees a cost: it sees `requires`.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping

from clashpilot.gamedata.pack import GamePack
from clashpilot.planning.model import task_id

# (data_id, instance) of an owned storage -> its finished level.
Storages = Mapping[tuple[int, int], int]


def _rows(pack: GamePack) -> dict[tuple[int, int], dict[str, int]]:
    """Capacity of each resource at each (data_id, level) of the pack's storage rows."""
    rows: dict[tuple[int, int], dict[str, int]] = defaultdict(dict)
    for entry in pack.data.storage:
        held = rows[(entry.data_id, entry.level)]
        held[entry.resource] = held.get(entry.resource, 0) + entry.capacity
    return dict(rows)


def capacities(pack: GamePack, storages: Storages) -> dict[str, int]:
    """Capacity of each resource: the sum of the `pack.data.storage` rows of the owned instances,
    each at its finished level. A resource no row names is absent (never compared)."""
    rows = _rows(pack)
    caps: dict[str, int] = defaultdict(int)
    for (data_id, _), level in sorted(storages.items()):
        for resource, amount in rows.get((data_id, level), {}).items():
            caps[resource] += amount
    return dict(caps)


def _split(name: str) -> tuple[int, int, int]:
    data_id, instance, level = name.split(":")
    return int(data_id), int(instance), int(level)


def storage_prerequisites(
    pack: GamePack,
    storages: Storages,
    upgrades: Mapping[str, int],
    candidates: Iterable[str],
) -> dict[str, tuple[str, ...] | None]:
    """The storage upgrades each candidate level waits for.

    `storages` holds the owned instances and their finished level; `upgrades` the task id and
    duration of each level that can happen (a task of the problem, or a running job and its
    time left). Only the candidates whose cost exceeds the capacity of a resource are answered:
    the task ids to require, or `None` when every available upgrade is not enough.
    """
    rows = _rows(pack)
    caps = capacities(pack, storages)
    storage_ids = {data_id for data_id, _ in rows}
    stores = {key: level for key, level in storages.items() if key[0] in storage_ids}
    answers: dict[str, tuple[str, ...] | None] = {}
    for name in sorted(candidates):
        data_id, instance, to_level = _split(name)
        row = pack.level(data_id, to_level)
        if row is None:
            continue
        chosen: dict[tuple[int, int], int] = {}
        reachable = True
        for resource, amount in sorted(row.cost.items()):
            if resource not in caps or amount <= caps[resource]:
                continue
            reached = dict(stores)
            held = caps[resource]
            while held < amount:
                options: list[tuple[int, int, tuple[int, int, int]]] = []
                for (store, index), level in reached.items():
                    following = level + 1
                    if (store, index) == (data_id, instance) and following >= to_level:
                        continue  # the level itself, or one that waits for it
                    if task_id(store, index, following) not in upgrades:
                        continue
                    gain = rows.get((store, following), {}).get(resource, 0) - rows.get(
                        (store, level), {}
                    ).get(resource, 0)
                    if gain > 0:
                        duration = upgrades[task_id(store, index, following)]
                        options.append((-gain, duration, (store, index, following)))
                if not options:
                    reachable = False
                    break
                lost_gain, _, (store, index, following) = min(options)
                held -= lost_gain
                reached[(store, index)] = following
                chosen[(store, index)] = max(chosen.get((store, index), 0), following)
            if not reachable:
                break
        if not reachable:
            answers[name] = None
        elif chosen:
            answers[name] = tuple(
                sorted(
                    (task_id(store, index, level) for (store, index), level in chosen.items()),
                    key=_split,
                )
            )
    return answers
