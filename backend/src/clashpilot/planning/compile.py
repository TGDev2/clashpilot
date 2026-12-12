"""Compile a village into a planning problem (SPEC section 4, Compilation, rules 1 to 9).

Pure: no I/O, no clock (`now` is a parameter). One village is planned at a time (ADR-BB1): `base`
is `home` (the default) or `builder`, and the problem only holds the items, running jobs, storage
and typed events of that village, under the same lane names (`builder` = its builders,
`lab` = its laboratory). An item whose lane is `none` gives no task, and a level without a pack
row is never estimated (ADR-2): it is listed in `Problem.excluded` with the reason
`missing_pack_row`.

Two readings the SPEC leaves open:

- The town hall requirement of a level is transitive: a troop level that needs a laboratory level
  needs the town hall level of that laboratory level. So the levels beyond the target town hall are
  neither created nor listed, whether the town hall is required directly or through a building.
- A running job counts for its `to_level` in the current level of an instance (the default target
  town hall and the gap used by `max_tasks`), but a `requires` is only met by a finished level; a
  level still running is required through the id of its frozen job.

The journal of E11 comes in as a `JournalState`, already replayed by `planning.journal`. Its jobs
apply after rule 2, so that the instances keep the ranks of the export and a started job keeps its
task id: a job of the journal starts on an instance at the level before it, a fact about a job of
the export changes its end (and keeps the start and slot an earlier plan gave it), and a job ended
by `now` leaves its instance at `to_level`. The storage capacity is the one of the owned storages
at their finished level, journal jobs included.

The problem is time only (ADR-T1): no resource is read nor required. A level beyond the storage
capacity requires the storage upgrades that make it possible (ADR-T2, through
`clashpilot.planning.storage`, after the candidates and before the cascade of exclusions); it is
left out with `exceeds_storage` only when no set of upgrades reaches it, or when it lies on a
cycle through such a requirement. `Problem.storage_requires` names those added requirements for
the explanations; no engine reads it.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

from clashpilot.gamedata.pack import INSTANT_UPGRADE_TAG, GamePack, Item, LevelRow
from clashpilot.ingest.state import ManualState, RunningJob, Village, VillageSnapshot
from clashpilot.planning.model import (
    ExcludedTask,
    FrozenJob,
    Modifier,
    Policy,
    Problem,
    Task,
    task_id,
)
from clashpilot.planning.storage import storage_prerequisites
from clashpilot.schedule.expand import expand_windows
from clashpilot.schedule.profile import ScheduleProfile

DAY_S = 86_400
HOUR_S = 3_600
HOME: Village = "home"
BUILDER_BASE: Village = "builder"
TOWN_HALL_TAG = "town_hall"
BUILDER_HUT_TAG = "builder_hut"
# Lanes with one worker when the building that owns them stands in the village, with its tag.
SINGLE_LANES = {"lab": "laboratory", "pet_house": "pet_house", "blacksmith": "blacksmith"}

MISSING_PACK_ROW = "missing_pack_row"
EXCEEDS_STORAGE = "exceeds_storage"
INSTANT_UPGRADE = "instant_upgrade"
MISSING_PREREQUISITE = "missing_prerequisite"
HORIZON_LIMIT = "horizon_limit"


@dataclass(frozen=True)
class JobFact:
    """What the journal knows of one started upgrade, beyond the export.

    A job of the journal has every field. A fact about a job of the export gives its end (after a
    `task_finished` or an item) and, when an earlier plan listed it, the start and slot kept from
    that plan. A field left None takes the value of rule 6.
    """

    task_id: str
    end: int
    start: int | None = None
    lane_slot: int | None = None


@dataclass(frozen=True)
class JournalState:
    jobs: tuple[JobFact, ...] = ()


@dataclass(frozen=True)
class RunningRef:
    """A job of the export still running at `now`, under its task id (rules 2 and 6)."""

    task_id: str
    lane: str
    end: int


class MissingInputError(ValueError):
    """An input the problem cannot do without; `missing` names each one."""

    def __init__(self, missing: Iterable[str]) -> None:
        self.missing: tuple[str, ...] = tuple(missing)
        super().__init__("missing input: " + ", ".join(self.missing))


@dataclass(frozen=True)
class _Instance:
    data_id: int
    index: int
    level: int  # last finished level
    job: RunningJob | None = None  # running after now, towards job.to_level
    town_hall: int = 0  # town hall level needed to build it (rule 3), 0 if owned
    known: JobFact | None = None  # what the journal knows of `job`

    @property
    def base(self) -> int:
        """The level the instance has once its frozen job ends."""
        return self.job.to_level if self.job is not None else self.level


@dataclass
class _Candidate:
    task: Task
    gap: int
    reason: str | None


# --------------------------------------------------------------------------- instances (rule 2)


def _owned_instances(
    snapshot: VillageSnapshot, pack: GamePack, now: int, base: Village = HOME
) -> dict[int, list[_Instance]]:
    """Instances of each item of `base`, ranked by level reached, running first, earliest end
    first."""
    levels: dict[int, list[int]] = defaultdict(list)
    for entry in snapshot.items:
        known = pack.item(entry.data_id)
        if entry.village != base or entry.level is None or known is None or known.village != base:
            continue
        levels[entry.data_id] += [entry.level] * entry.count
    jobs: dict[int, list[RunningJob]] = defaultdict(list)
    for job in snapshot.running:
        if job.village == base and job.data_id in levels:
            jobs[job.data_id].append(job)

    owned: dict[int, list[_Instance]] = {}
    for data_id in sorted(levels):
        free = sorted(levels[data_id])
        states: list[tuple[int, RunningJob | None]] = []
        for job in sorted(jobs[data_id], key=lambda j: (j.finish_at, j.to_level)):
            if job.to_level - 1 not in free:
                continue  # a job that matches no instance of the export
            free.remove(job.to_level - 1)
            # A job finished at `now` has left its instance at `to_level`.
            states.append((job.to_level, None) if job.finish_at <= now else (job.to_level - 1, job))
        states += [(level, None) for level in free]
        states.sort(
            key=lambda s: (
                -(s[1].to_level if s[1] is not None else s[0]),
                0 if s[1] is not None else 1,
                s[1].finish_at if s[1] is not None else 0,
            )
        )
        owned[data_id] = [
            _Instance(data_id, index, level, job) for index, (level, job) in enumerate(states)
        ]
    return owned


def _count_at(item: Item, town_hall: int | None) -> int:
    """`max_count_by_th` at `town_hall`: the value of the largest key not above it."""
    keys = sorted(int(key) for key in item.max_count_by_th)
    usable = [key for key in keys if town_hall is None or key <= town_hall]
    return item.max_count_by_th[str(usable[-1])] if usable else 0


def _unlocked_instances(
    pack: GamePack, owned: Mapping[int, list[_Instance]], target: int | None, base: Village
) -> dict[int, list[_Instance]]:
    """Rule 3: the instances the target town hall allows beyond those owned, from level 0."""
    added: dict[int, list[_Instance]] = {}
    for item in pack.data.items:
        if item.village != base or not item.max_count_by_th:
            continue
        have = len(owned.get(item.data_id, []))
        allowed = _count_at(item, target)
        keys = sorted(int(key) for key in item.max_count_by_th)
        fresh = []
        for index in range(have, allowed):
            needed = next(key for key in keys if _count_at(item, key) >= index + 1)
            fresh.append(_Instance(item.data_id, index, 0, None, needed))
        if fresh:
            added[item.data_id] = fresh
    return added


def running_jobs(
    snapshot: VillageSnapshot, pack: GamePack, now: int, base: Village = HOME
) -> tuple[RunningRef, ...]:
    """The jobs of the export still running at `now`, under the task ids `compile_problem` uses."""
    refs: list[RunningRef] = []
    for data_id, instances in _owned_instances(snapshot, pack, now, base).items():
        item = pack.item(data_id)
        if item is None or item.lane == "none":
            continue
        for instance in instances:
            if instance.job is not None:
                name = task_id(data_id, instance.index, instance.job.to_level)
                refs.append(RunningRef(name, item.lane, instance.job.finish_at))
    return tuple(sorted(refs, key=lambda ref: ref.task_id))


# --------------------------------------------------------------------------- journal jobs


def split_task_id(name: str) -> tuple[int, int, int]:
    """`(data_id, instance, to_level)` of a task id; ValueError if it has another shape."""
    data_id, instance, to_level = name.split(":")
    return int(data_id), int(instance), int(to_level)


def _fits(instance: _Instance, to_level: int) -> bool:
    """The instance runs a job towards `to_level`, or stands idle just below it."""
    if instance.job is not None:
        return instance.job.to_level == to_level
    return instance.level == to_level - 1


def _with_fact(
    instance: _Instance, fact: JobFact, to_level: int, now: int, base: Village
) -> _Instance:
    if fact.end <= now:
        return replace(instance, level=to_level, job=None, known=None)
    job = instance.job
    if job is None:
        job = RunningJob(instance.data_id, fact.end, to_level, "journal", base)
    return replace(instance, level=to_level - 1, job=replace(job, finish_at=fact.end), known=fact)


def _apply_jobs(
    instances: Mapping[int, list[_Instance]],
    facts: Sequence[JobFact],
    now: int,
    base: Village = HOME,
) -> tuple[dict[int, list[_Instance]], list[JobFact]]:
    """Put each fact on its instance; return the instances and the facts that found none.

    A fact goes to the instance its task id names when that instance fits; the others of the same
    class `(data_id, to_level)` go to the remaining fitting instances by rank (SPEC section 4,
    rule 2), so that a new export ranking the instances otherwise doubles nothing.
    """
    out = {data_id: list(found) for data_id, found in instances.items()}
    groups: dict[tuple[int, int], list[tuple[int, JobFact]]] = defaultdict(list)
    for fact in facts:
        try:
            data_id, index, to_level = split_task_id(fact.task_id)
        except ValueError:
            continue
        groups[(data_id, to_level)].append((index, fact))
    left: list[JobFact] = []
    for (data_id, to_level), group in sorted(groups.items()):
        found = out.get(data_id)
        if not found:
            left.extend(fact for _, fact in group)
            continue
        position = {instance.index: k for k, instance in enumerate(found)}
        taken: set[int] = set()
        rest: list[JobFact] = []
        for index, fact in sorted(group, key=lambda g: (g[0], g[1].task_id)):
            k = position.get(index)
            if k is not None and _fits(found[k], to_level):
                taken.add(k)
                found[k] = _with_fact(found[k], fact, to_level, now, base)
            else:
                rest.append(fact)
        free = [
            k for k, instance in enumerate(found) if k not in taken and _fits(instance, to_level)
        ]
        for k, fact in zip(free, rest, strict=False):
            found[k] = _with_fact(found[k], fact, to_level, now, base)
        left.extend(rest[len(free) :])
    return out, left


# --------------------------------------------------------------------------- town hall (rule 1)


class _TownHallNeeds:
    """Town hall level a pack level needs, through its requirements and its previous level."""

    def __init__(self, pack: GamePack, town_hall_id: int | None) -> None:
        self._pack = pack
        self._town_hall_id = town_hall_id
        self._known: dict[tuple[int, int], int] = {}
        self._visiting: set[tuple[int, int]] = set()

    def __call__(self, data_id: int, level: int) -> int:
        if self._town_hall_id is None or level < 1:
            return 0
        if data_id == self._town_hall_id:
            return level
        key = (data_id, level)
        if key in self._known:
            return self._known[key]
        if key in self._visiting:
            return 0  # a cycle in the pack requirements
        self._visiting.add(key)
        needed = self(data_id, level - 1)
        row = self._pack.level(data_id, level)
        for requirement in row.requires if row is not None else ():
            needed = max(needed, self(requirement.data_id, requirement.level))
        self._visiting.discard(key)
        self._known[key] = needed
        return needed


def _top_level(pack: GamePack, data_id: int, needs: _TownHallNeeds, target: int | None) -> int:
    """Rule 1: the highest pack level whose town hall requirement is within the target."""
    return max(
        (
            row.level
            for row in pack.levels_of(data_id)
            if target is None or needs(data_id, row.level) <= target
        ),
        default=0,
    )


# --------------------------------------------------------------------------- lanes and storage


def _lane_owners(pack: GamePack, town_hall_id: int | None, base: Village) -> dict[str, set[int]]:
    """Items of `base` owning each single lane: tagged as such, or required by the levels of that
    lane."""
    owners: dict[str, set[int]] = {lane: set() for lane in SINGLE_LANES}
    mine = [item for item in pack.data.items if item.village == base]
    lane_of: dict[int, str] = {item.data_id: item.lane for item in mine}
    for item in mine:
        for lane, tag in SINGLE_LANES.items():
            if tag in item.tags:
                owners[lane].add(item.data_id)
    for row in pack.data.levels:
        owner_lane = lane_of.get(row.data_id)
        if owner_lane is None or owner_lane not in owners:
            continue
        for requirement in row.requires:
            if (
                requirement.data_id != town_hall_id
                and lane_of.get(requirement.data_id) != owner_lane
            ):
                owners[owner_lane].add(requirement.data_id)
    return owners


# --------------------------------------------------------------------------- candidates (rules 4-5)


def _reason(item: Item, row: LevelRow | None) -> str | None:
    if row is None:
        return MISSING_PACK_ROW
    if INSTANT_UPGRADE_TAG in item.tags:
        return INSTANT_UPGRADE
    return None


def _candidates(
    pack: GamePack,
    instances: Mapping[int, list[_Instance]],
    needs: _TownHallNeeds,
    target: int | None,
    town_hall_id: int | None,
) -> dict[str, _Candidate]:
    def finished(data_id: int, level: int) -> bool:
        first = instances.get(data_id)
        return first is not None and len(first) > 0 and first[0].level >= level

    candidates: dict[str, _Candidate] = {}
    for data_id in sorted(instances):
        item = pack.item(data_id)
        if item is None or item.lane == "none":
            continue
        top = _top_level(pack, data_id, needs, target)
        tags = tuple(dict.fromkeys([*item.tags, item.kind]))
        for instance in instances[data_id]:
            for level in range(instance.base + 1, top + 1):
                row = pack.level(data_id, level)
                requires: set[str] = set()
                if level - 1 > instance.level:
                    requires.add(task_id(data_id, instance.index, level - 1))
                needed = [(r.data_id, r.level) for r in row.requires] if row is not None else []
                if level == 1 and instance.town_hall and town_hall_id is not None:
                    needed.append((town_hall_id, instance.town_hall))
                requires |= {
                    task_id(other, 0, at_least)
                    for other, at_least in needed
                    if not finished(other, at_least)
                }
                duration = row.duration_s if row is not None else 0
                task = Task(
                    id=task_id(data_id, instance.index, level),
                    data_id=data_id,
                    instance=instance.index,
                    to_level=level,
                    lane=item.lane,
                    duration_s=duration,
                    requires=tuple(sorted(requires)),
                    value=duration / HOUR_S,
                    category=item.category,
                    tags=tags,
                )
                candidates[task.id] = _Candidate(task, level - instance.base, _reason(item, row))
    return candidates


def _with_storage(
    pack: GamePack,
    owned: Mapping[int, list[_Instance]],
    candidates: Mapping[str, _Candidate],
    now: int,
) -> dict[str, tuple[str, ...]]:
    """SPEC 4.2: a candidate the storage capacity cannot hold requires the storage upgrades
    that make it possible, or is left out with `exceeds_storage` when none does; the levels of
    a cycle through such a requirement are left out too. Returns the storage requirements
    added to each candidate."""
    storages = {(data_id, i.index): i.level for data_id, found in owned.items() for i in found}
    upgrades = {name: c.task.duration_s for name, c in candidates.items() if c.reason is None}
    for data_id, found in owned.items():
        for instance in found:
            if instance.job is not None:
                name = task_id(data_id, instance.index, instance.job.to_level)
                upgrades[name] = max(0, instance.job.finish_at - now)
    pending = [name for name, c in candidates.items() if c.reason is None]
    added: dict[str, tuple[str, ...]] = {}
    for name, required in storage_prerequisites(pack, storages, upgrades, pending).items():
        candidate = candidates[name]
        if required is None:
            candidate.reason = EXCEEDS_STORAGE
            continue
        added[name] = required
        merged = sorted({*candidate.task.requires, *required})
        candidate.task = replace(candidate.task, requires=tuple(merged))
    for name in _storage_cycles(candidates, added):
        candidates[name].reason = EXCEEDS_STORAGE
        added.pop(name, None)
    return added


def _storage_cycles(
    candidates: Mapping[str, _Candidate], added: Mapping[str, tuple[str, ...]]
) -> set[str]:
    """The candidates on a cycle of `requires` that holds a storage requirement (Tarjan)."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    path: list[str] = []
    on_path: set[str] = set()
    found: set[str] = set()

    def follow(name: str) -> list[str]:
        return [r for r in candidates[name].task.requires if r in candidates]

    for root in sorted(candidates):
        if root in index:
            continue
        # Iterative depth-first search: a pack may chain hundreds of levels.
        stack: list[tuple[str, int]] = [(root, 0)]
        index[root] = low[root] = len(index)
        path.append(root)
        on_path.add(root)
        while stack:
            name, position = stack[-1]
            following = follow(name)
            if position < len(following):
                stack[-1] = (name, position + 1)
                nxt = following[position]
                if nxt not in index:
                    index[nxt] = low[nxt] = len(index)
                    path.append(nxt)
                    on_path.add(nxt)
                    stack.append((nxt, 0))
                elif nxt in on_path:
                    low[name] = min(low[name], index[nxt])
                continue
            stack.pop()
            if stack:
                parent = stack[-1][0]
                low[parent] = min(low[parent], low[name])
            if low[name] == index[name]:
                component: set[str] = set()
                while True:
                    member = path.pop()
                    on_path.discard(member)
                    component.add(member)
                    if member == name:
                        break
                looped = len(component) > 1 or name in follow(name)
                if looped and any(
                    required in component
                    for member in component
                    for required in added.get(member, ())
                ):
                    found |= component
    return found


def _cascade(candidates: Mapping[str, _Candidate], frozen_ids: set[str]) -> dict[str, str]:
    """Reason of each excluded candidate, a dependent taking the reason of its cause."""
    resolved: dict[str, str | None] = {}

    def reason_of(name: str, visiting: set[str]) -> str | None:
        if name in resolved:
            return resolved[name]
        candidate = candidates[name]
        reason = candidate.reason
        if reason is None:
            visiting.add(name)
            for required in candidate.task.requires:
                if required in frozen_ids:
                    continue
                if required not in candidates or required in visiting:
                    reason = MISSING_PREREQUISITE
                else:
                    reason = reason_of(required, visiting)
                if reason is not None:
                    break
            visiting.discard(name)
        resolved[name] = reason
        return reason

    out: dict[str, str] = {}
    for name in sorted(candidates):
        reason = reason_of(name, set())
        if reason is not None:
            out[name] = reason
    return out


def _gold_pass_modifiers(manual: ManualState, now: int) -> tuple[Modifier, ...]:
    """The gold pass as duration modifiers of the builder and lab lanes, whichever village is
    compiled; one that has ended, or a 100 percent lane, adds nothing."""
    gold_pass = manual.gold_pass
    if gold_pass is None or gold_pass.end <= now:
        return ()
    return tuple(
        Modifier(now, gold_pass.end, lane, pct)
        for lane, pct in (
            ("builder", gold_pass.builder_duration_pct),
            ("lab", gold_pass.lab_duration_pct),
        )
        if pct != 100
    )


def _select(
    candidates: dict[str, _Candidate], frozen_ids: set[str], max_tasks: int
) -> tuple[list[Task], list[ExcludedTask]]:
    """Rule 5: exclusions, then the task cap, each cascading to the dependents."""
    reasons = _cascade(candidates, frozen_ids)
    kept = sorted(
        (c for name, c in candidates.items() if name not in reasons),
        key=lambda c: (c.gap, c.task.id),
    )
    if len(kept) > max_tasks:
        for candidate in kept[max_tasks:]:
            candidate.reason = HORIZON_LIMIT
        reasons = _cascade(candidates, frozen_ids)

    def order(task: Task) -> tuple[int, int, int]:
        return (task.data_id, task.instance, task.to_level)

    tasks = sorted((c.task for name, c in candidates.items() if name not in reasons), key=order)
    excluded = [
        ExcludedTask(
            data_id=candidates[name].task.data_id,
            to_level=candidates[name].task.to_level,
            reason=reason,
            instance=candidates[name].task.instance,
        )
        for name, reason in sorted(reasons.items(), key=lambda kv: order(candidates[kv[0]].task))
    ]
    return tasks, excluded


# --------------------------------------------------------------------------- frozen jobs (rule 6)


@dataclass(frozen=True)
class _Draft:
    name: str
    lane: str
    start: int
    end: int
    extra: bool
    slot: int | None


def _free_slot(used: set[int], first: int) -> int:
    slot = first
    while slot in used:
        slot += 1
    used.add(slot)
    return slot


def _frozen_jobs(
    pack: GamePack,
    instances: Mapping[int, list[_Instance]],
    snapshot: VillageSnapshot,
    lanes: Mapping[str, int],
    now: int,
) -> list[FrozenJob]:
    drafts: list[_Draft] = []
    for data_id, found in instances.items():
        item = pack.item(data_id)
        if item is None or item.lane == "none":
            continue
        for instance in found:
            job, known = instance.job, instance.known
            if job is None:
                continue
            if known is not None and known.start is not None:
                start = known.start
            else:
                row = pack.level(data_id, job.to_level)
                begun = job.finish_at - row.duration_s if row is not None else snapshot.exported_at
                start = min(now, begun)
            drafts.append(
                _Draft(
                    task_id(data_id, instance.index, job.to_level),
                    item.lane,
                    start,
                    job.finish_at,
                    job.extra,
                    known.lane_slot if known is not None else None,
                )
            )

    frozen: list[FrozenJob] = []
    for lane in sorted({draft.lane for draft in drafts}):
        mine = sorted((d for d in drafts if d.lane == lane), key=lambda d: (d.end, d.name))
        # A slot the journal or an earlier plan gave is kept. Every other regular job runs at
        # `now`, so each takes the lowest free slot; extra ones come after the lane's capacity.
        used = {d.slot for d in mine if d.slot is not None}
        slots = {d.name: d.slot for d in mine if d.slot is not None}
        for draft in mine:
            if draft.slot is None and not draft.extra:
                slots[draft.name] = _free_slot(used, 0)
        first_extra_slot = max(lanes.get(lane, 0), max(used, default=-1) + 1)
        for draft in mine:
            if draft.slot is None and draft.extra:
                slots[draft.name] = _free_slot(used, first_extra_slot)
        for draft in mine:
            frozen.append(
                FrozenJob(draft.name, lane, slots[draft.name], draft.start, draft.end, draft.extra)
            )
    return sorted(frozen, key=lambda job: (job.lane, job.lane_slot))


# --------------------------------------------------------------------------- builders (rule 8)


def builder_base_estimate(snapshot: VillageSnapshot, pack: GamePack) -> int:
    """Builders of the builder base when none is typed in (ADR-BB4): the upgrades of the export
    running at once on the builder lane of the builder village, at least 1.

    The export is one instant, so every job it lists runs at once. A job of the extra worker and
    an item the pack does not place in the builder village on the builder lane do not count.
    """
    running = 0
    for job in snapshot.running:
        item = pack.item(job.data_id)
        if (
            job.village == BUILDER_BASE
            and not job.extra
            and item is not None
            and item.village == BUILDER_BASE
            and item.lane == "builder"
        ):
            running += 1
    return max(1, running)


# --------------------------------------------------------------------------- entry point


def compile_problem(
    snapshot: VillageSnapshot,
    manual: ManualState,
    pack: GamePack,
    schedule_profile: ScheduleProfile | None,
    now: int,
    horizon_days: int,
    target_th: int | None = None,
    max_tasks: int = 400,
    journal: JournalState | None = None,
    base: Village = HOME,
) -> Problem:
    """The problem of planning the village `base` of `snapshot` from `now` for `horizon_days`
    days.

    `journal` is what happened since the export (E11), already replayed: only its jobs are read.
    No resource is read nor required; a level beyond the storage capacity requires the storage
    upgrades that make it possible (SPEC 4.2).
    """
    journal = journal if journal is not None else JournalState()
    exported = _owned_instances(snapshot, pack, now, base)
    owned, left = _apply_jobs(exported, journal.jobs, now, base)
    town_hall = next(
        (i for i in pack.data.items if TOWN_HALL_TAG in i.tags and i.village == base), None
    )
    town_hall_id = town_hall.data_id if town_hall is not None else None

    # Rule 1: the target town hall.
    target: int | None = None
    if town_hall_id is not None:
        current = owned[town_hall_id][0].base if owned.get(town_hall_id) else 0
        if target_th is not None:
            target = target_th
        elif pack.level(town_hall_id, current + 1) is not None:
            target = current + 1
        else:
            target = current

    # Rules 2 to 5: instances, unlocks, prerequisites and exclusions.
    instances = {data_id: list(found) for data_id, found in owned.items()}
    unlocked, _ = _apply_jobs(_unlocked_instances(pack, owned, target, base), left, now, base)
    for data_id, fresh in unlocked.items():
        instances.setdefault(data_id, []).extend(fresh)
    needs = _TownHallNeeds(pack, town_hall_id)
    candidates = _candidates(pack, instances, needs, target, town_hall_id)
    storage_requires = _with_storage(pack, owned, candidates, now)

    # Rule 8 (builders) is needed by rule 6 for the slots of the frozen jobs.
    builders: int | None
    if base == BUILDER_BASE:
        builders = manual.builder_base_builders
        if builders is None:
            builders = builder_base_estimate(snapshot, pack)
    else:
        huts = sum(
            len(found)
            for data_id, found in owned.items()
            if (item := pack.item(data_id)) is not None and BUILDER_HUT_TAG in item.tags
        )
        builders = manual.builders_total if manual.builders_total is not None else huts or None
    lanes: dict[str, int] = {"builder": builders or 0}
    for lane, owners in _lane_owners(pack, town_hall_id, base).items():
        if any(data_id in owned for data_id in owners):
            lanes[lane] = 1

    # Rule 6: running jobs, those of the export and those of the journal.
    frozen = _frozen_jobs(pack, instances, snapshot, lanes, now)
    tasks, excluded = _select(candidates, {job.task_id for job in frozen}, max_tasks)

    # Rule 8: mandatory inputs, the schedule and the builders only.
    missing: list[str] = []
    if schedule_profile is None:
        missing.append("schedule_profile")
    if builders is None:
        missing.append("builders_total")
    if missing or schedule_profile is None:
        raise MissingInputError(missing)

    horizon_end = now + horizon_days * DAY_S
    rules = schedule_profile.policy
    return Problem(
        now=now,
        horizon_end=horizon_end,
        lanes=lanes,
        tasks=tuple(tasks),
        frozen=tuple(frozen),
        calendar=expand_windows(schedule_profile, now, horizon_end),
        policy=Policy(
            mode=rules.mode,
            tolerance_s=rules.tolerance_minutes * 60,
            max_logins_per_day=rules.max_logins_per_day,
        ),
        modifiers=(
            *(
                Modifier(e.start, e.end, e.lane, e.duration_pct)
                for e in manual.events
                if e.base == base
            ),
            *_gold_pass_modifiers(manual, now),
        ),
        excluded=tuple(excluded),
        storage_requires={
            task.id: storage_requires[task.id] for task in tasks if task.id in storage_requires
        },
    )
