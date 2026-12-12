"""Acceptance tests for T15: the `score-weights` experiment of the objective (SPEC 4.6, ADR-T4).

Frozen with the task.

Guarantees:

- `docs/bench/experiments/score-weights.json` exists (terms and default weights of the score), of
  theme `objective`, and `node scripts/bench.mjs experiments --check` exits 0.
- Its `baseline` and `candidate` measures cover the ten scenarios for every registered engine,
  with the scenario fingerprints of `docs/bench/before.json`. They are one-pass measures (SPEC 4.6
  protocol, not the full 3-pass measure): `seconds.passes` holds one value per scenario-engine
  pair, four at most for a remeasured pair.
- Kept (`kept: true`): the verdict recomputed by `compare` is `keep` (at least one better measure,
  none worse on any scenario nor any engine), every entry of its `candidate` measure has
  `status: "ok"`, and `sleep_ends` is 0 there in the strict scenarios. Abandoned: `notes` (a
  non-empty text) says the weights and terms tried and why it is abandoned, and `pinned_changes`
  is empty.
- `GET /api/meta/strategies` answers, for each strategy, weights whose keys are fields of
  `Objective`, and the ten strategies keep their constraints (`town_hall_last`, `war_windows`,
  `goal`).
- Kept: every pinned value that changed (`DEFAULT_OBJECTIVE`, fields of `Objective`, digest of
  `strategies.json`, texts) is listed in `pinned_changes`, with its old and new value.

Readings fixed here:

- The experiment file follows the shape of T02 (`planbench/experiments.py`): `baseline` and
  `candidate` are file names under `docs/bench/experiments/score-weights/`, each a measure file
  `{"scenarios": {id: {"engines": {engine: entry}}}, "commit": ...}`; `pinned_changes` is a list
  of strings, `notes` a string.
- "the ten scenarios" and "the fingerprints of `before.json`": every scenario id of
  `docs/bench/before.json`, and for each pair the `fingerprint` of the same pair there.
- "every registered engine": the engines of `PLANNERS` (after importing `clashpilot.planning`)
  that `before.json` also measured, so that a later change of the engine set (T23) does not change
  what this experiment had to measure (SPEC 6: no dependence on the number of engines).
- "one value per pair, four at most for a remeasured pair": `seconds.passes` holds between one and
  four values, in both measures, for every pair the measure holds.
- "the verdict recomputed by `compare`": `node scripts/bench.mjs compare <baseline> <candidate>
  --json` (the T02 shape, key `verdict`).
- "the strict scenarios": the scenarios whose `schedule.json` policy mode is `strict`.
- Abandoned: `notes` is a non-empty text and `pinned_changes` is `[]`; what the text says (the
  weights and terms tried, why the experiment is abandoned) is left to the human reader.
- "weights whose keys are fields of `Objective`": for every strategy of the answer, each key of
  `weights` is the name of a field of the dataclass `Objective` of
  `clashpilot.planning.objective`, as the code holds it when the test runs (a term added by the
  experiment is a field like the others). The app is `create_app` with a `Settings` on an empty
  temporary data folder.
- "the ten strategies keep their constraints": the ten keys of
  `backend/src/clashpilot/planning/strategies.json` at `REFERENCE` (the commit the task started
  from) are exactly the keys the answer lists, and for each of them `load_strategies()[key]
  .constraints` equals the set of its `constraints` at `REFERENCE` (the API does not show the
  constraints; `load_strategies` is what the server reads).
- The strategies guarantee is already true on the code the task starts from. Its test first judges
  the answer, so a broken answer is named by its own assertion, then requires the recorded
  experiment: it is red until the experiment is done.
- "every pinned value that changed", for a kept experiment: the values are compared between two
  commits the experiment fixes, so later tasks cannot change this reading: `old` = the `commit` of
  its `baseline` measure (the code before the change; a copied measure keeps the commit it was
  taken on), `new` = the commit that added `score-weights.json` (`HEAD` while git does not hold
  it). When git added the file of another experiment (`docs/bench/experiments/<id>.json`) after
  `old` and no later than `new`, `old` is the latest such commit instead: a copied `baseline`
  predates the earlier records, and what an earlier experiment changed is listed in its own file
  (the protocol records an experiment before the next one starts). A value is listed when one
  entry of `pinned_changes` holds it. "with its old and new value": the entry holds a spelling of
  the old value (when there was one) and a spelling of the new value (when there is one). A number
  is found written as Python prints it, with `_` or `,` between thousands, or (a float) without
  its `.0`.
  - `DEFAULT_OBJECTIVE`: the weights of `clashpilot.planning.service.DEFAULT_OBJECTIVE`
    (`dataclasses.asdict`) and the field defaults of `clashpilot.planning.objective.Objective`,
    each read by importing `backend/src/clashpilot` as git holds it at the commit (`git archive`
    into a temporary folder, a separate Python process of the same interpreter). A weight whose
    value differs, appears or is gone is named in one entry that also holds `DEFAULT_OBJECTIVE`
    and its values.
  - the fields of `Objective`: a field whose default differs, appears or is gone is named in one
    entry that also holds its values (the name alone for a field without default).
  - the digest of `strategies.json`: the sha256 of its canonical JSON (sorted keys, separators
    `,` and `:`, non-ASCII kept), the digest `tests/unit/test_strict_rollout_guards.py` pins, of
    `backend/src/clashpilot/planning/strategies.json` at both commits. When it differs, one entry
    holds the old digest and the new one. Besides, in each Python file of `backend/tests` that
    exists at `old` and that git shows modified or deleted at `new`, the string constants,
    docstrings aside, that are a sha256 digest (64 lower-case hexadecimal characters,
    `PROGRESS_DIGESTS` among them): a digest gone at `new` is an old value, held by one entry with
    one of the digests the file gained when it gained any.
  - texts: in each Python file of `backend/tests/acceptance`, and in the two strict probes
    (`tests/unit/test_strict_rollout_guards.py`, `tests/unit/test_strict_avoidable_idle_gap.py`),
    that exists at `old` and that git shows modified or deleted at `new`, the literal constants
    (texts and numbers; booleans, `None` and docstrings aside), counted with their repeats. Each
    literal whose count dropped is an old value, held by one entry with one of the literals whose
    count grew when any did. A text pinned otherwise is only checked by the human reader (see the
    task report).

Every helper that decides something is first checked on what the repository already holds: the
recorded experiments `base-policy` (abandoned) and `solver-bound` (kept) and `before.json` for the
experiment and measure readers, `home-small-strict` for the strict reading, the answer of the
present app for the strategies reader (which refuses it once broken by hand: an unknown weight, a
lost strategy, a changed constraint), the history of the repository for the git readers (the
commit `71b35d9` that removed a field of `Objective`, one weight of `DEFAULT_OBJECTIVE` and changed
the `strategies.json` digest; the commit that recorded `solver-bound`, inside the window of
`base-policy`; the commit that dropped the literal `70` of the frozen simulator test) and an empty
experiments folder for the command runner.
"""

from __future__ import annotations

import ast
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
BENCH = ROOT / "scripts" / "bench.mjs"
SCENARIOS = ROOT / "backend" / "planbench" / "scenarios"
BEFORE = ROOT / "docs" / "bench" / "before.json"
EXPERIMENTS = ROOT / "docs" / "bench" / "experiments"
EXPERIMENT_ID = "score-weights"
THEME = "objective"
STRATEGIES = "backend/src/clashpilot/planning/strategies.json"
SOURCE = "backend/src/clashpilot"
TESTS = "backend/tests"
FROZEN_DIR = "backend/tests/acceptance/"
STRICT_PROBES = (
    "backend/tests/unit/test_strict_rollout_guards.py",
    "backend/tests/unit/test_strict_avoidable_idle_gap.py",
)

# The commit the task started from: the strategies and their constraints the experiment keeps.
REFERENCE = "a5e6c57b2374180cd6e798107312d95d709f693e"
TEN = 10

# Witnesses read in the repository: an abandoned and a kept experiment of earlier tasks, the
# commit that recorded the kept one, the commit that removed a field of Objective and changed the
# strategies digest, and the commit that dropped a number of the frozen simulator test.
ABANDONED = "base-policy"
KEPT = "solver-bound"
RECORDED_BOUND = "aa6e14aafdad6ae0e4e22a6c449892c2ad21f8e4"
TIME_ONLY = "71b35d9283891e8715ad43fcf4a41fabb948870a"
OLD_STRATEGIES = "503be85f5b2b6b0d06fcdefbe14e533014ff0d6acda2d43bcad386c1faa72cc9"
NEW_STRATEGIES = "930b9256fa2946caec8b35b28ee5df3f793a99d7b737eed6fc0ac2c5af87541c"
SIMULATOR_TEST = "backend/tests/acceptance/test_simulator_acceptance.py"
LITERAL_DROPPED = "664d8a76e7c4ae0306e9b964faebface4c797b12"
DROPPED_NUMBER = 70

SCENARIO = "home-small-strict"
DIGEST = re.compile(r"[0-9a-f]{64}")
PRESENT_DEFAULT = {
    "value": 1.0,
    "goal": 0.0,
    "idle": 0.1,
    "night": 0.2,
    "logins": 0.05,
    "perturbation": 0.0,
    "preferred": 0.1,
}
PRESENT_FIELDS = {
    "value": 1.0,
    "goal": 0.0,
    "idle": 0.0,
    "night": 0.0,
    "logins": 0.0,
    "perturbation": 0.0,
    "preferred": 0.0,
}


# --------------------------------------------------------------------------- command line


def run(arguments: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        arguments,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=19,
        check=False,
    )


def bench(*arguments: str | Path) -> subprocess.CompletedProcess[str]:
    assert BENCH.is_file(), "scripts/bench.mjs is missing"
    return run(["node", str(BENCH), *(str(argument) for argument in arguments)], ROOT)


def described(result: subprocess.CompletedProcess[Any]) -> str:
    return f"exit {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"


def git(*arguments: str) -> subprocess.CompletedProcess[str]:
    return run(["git", "-c", "core.quotepath=off", *arguments], ROOT)


def git_show(commit: str, path: str) -> str | None:
    done = git("show", f"{commit}:{path}")
    return done.stdout if done.returncode == 0 else None


def git_lines(*arguments: str) -> list[str]:
    done = git(*arguments)
    assert done.returncode == 0, described(done)
    return [line.strip() for line in done.stdout.splitlines() if line.strip()]


def resolved(commit: str) -> str:
    return git_lines("rev-parse", "--verify", f"{commit}^{{commit}}")[0]


def is_ancestor(first: str, second: str) -> bool:
    done = git("merge-base", "--is-ancestor", first, second)
    assert done.returncode in (0, 1), described(done)
    return done.returncode == 0


def inside(commit: str, old: str, new: str) -> bool:
    """`commit` comes after `old` and no later than `new` in the history."""
    return (
        resolved(commit) != resolved(old) and is_ancestor(old, commit) and is_ancestor(commit, new)
    )


def added_commit(path: str) -> str | None:
    """The commit that first added `path`; None while git does not hold the file."""
    commits = git_lines("log", "--diff-filter=A", "--format=%H", "--", path)
    return commits[-1] if commits else None


def changed_tests(old: str, new: str) -> list[str]:
    """The Python files of `backend/tests` at `old` that `new` modified or deleted."""
    names = git_lines(
        "diff", "--name-only", "--no-renames", "--diff-filter=MD", old, new, "--", TESTS
    )
    return sorted(name for name in names if name.endswith(".py"))


def frozen(path: str) -> bool:
    return path.startswith(FROZEN_DIR) or path in STRICT_PROBES


# --------------------------------------------------------------------------- experiment files


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def before() -> dict[str, Any]:
    data: dict[str, Any] = read_json(BEFORE)
    return data


def experiment_file(experiment_id: str) -> str:
    return f"docs/bench/experiments/{experiment_id}.json"


def experiment(experiment_id: str = EXPERIMENT_ID) -> dict[str, Any]:
    path = EXPERIMENTS / f"{experiment_id}.json"
    assert path.is_file(), (
        f"{experiment_file(experiment_id)} is missing: "
        f"the {experiment_id} experiment has not been recorded"
    )
    doc = read_json(path)
    assert isinstance(doc, dict), f"the {experiment_id} experiment file must hold one JSON object"
    return doc


def measure_path(experiment_id: str, role: str) -> Path:
    name = experiment(experiment_id).get(role)
    assert isinstance(name, str) and name, f"the {experiment_id} experiment names no `{role}` file"
    path = EXPERIMENTS / experiment_id / name
    assert path.is_file(), f"the `{role}` measure {path.relative_to(ROOT).as_posix()} is missing"
    return path


def measure(experiment_id: str, role: str) -> dict[str, Any]:
    data = read_json(measure_path(experiment_id, role))
    assert isinstance(data, dict) and isinstance(data.get("scenarios"), dict), (
        f"the `{role}` measure of {experiment_id} is not a measure file"
    )
    return data


def measure_commit(experiment_id: str, role: str) -> str:
    commit = measure(experiment_id, role).get("commit")
    assert isinstance(commit, str) and commit, (
        f"the `{role}` measure of {experiment_id} records no commit"
    )
    return commit


def kept(experiment_id: str = EXPERIMENT_ID) -> bool:
    value = experiment(experiment_id).get("kept")
    assert isinstance(value, bool), f"`kept` of the {experiment_id} experiment must be a boolean"
    return value


def pinned_entries(experiment_id: str = EXPERIMENT_ID) -> list[str]:
    entries = experiment(experiment_id).get("pinned_changes")
    assert isinstance(entries, list) and all(isinstance(e, str) for e in entries), (
        f"`pinned_changes` of {experiment_id} must be a list of texts: {entries!r}"
    )
    return entries


def pairs(data: dict[str, Any]) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """Every (scenario, engine, entry) of a measure file."""
    for scenario, content in data["scenarios"].items():
        for engine, entry in content.get("engines", {}).items():
            yield scenario, engine, entry


def entry_of(data: dict[str, Any], scenario: str, engine: str) -> dict[str, Any] | None:
    found = data["scenarios"].get(scenario, {}).get("engines", {}).get(engine)
    return found if isinstance(found, dict) else None


def uncovered(data: dict[str, Any], engines: list[str]) -> list[str]:
    """The pairs of `before.json` scenarios x `engines` absent from `data` or of another print."""
    reference = before()
    wrong: list[str] = []
    for scenario in reference["scenarios"]:
        for engine in engines:
            expected = entry_of(reference, scenario, engine)
            found = entry_of(data, scenario, engine)
            if found is None:
                wrong.append(f"{scenario} {engine}: absent")
            elif expected is None or found.get("fingerprint") != expected.get("fingerprint"):
                wrong.append(f"{scenario} {engine}: fingerprint differs from before.json")
    return wrong


def pass_counts(data: dict[str, Any]) -> dict[tuple[str, str], int]:
    counts: dict[tuple[str, str], int] = {}
    for scenario, engine, entry in pairs(data):
        passes = entry.get("seconds", {}).get("passes") if entry.get("status") == "ok" else [0]
        counts[(scenario, engine)] = len(passes) if isinstance(passes, list) else 0
    return counts


def outside_passes(data: dict[str, Any]) -> dict[str, int]:
    """The pairs whose `seconds.passes` does not hold one to four values."""
    return {f"{s} {e}": n for (s, e), n in pass_counts(data).items() if not 1 <= n <= 4}


def registered_engines() -> list[str]:
    import clashpilot.planning  # noqa: F401  (registers the engines)
    from clashpilot.planning.registry import PLANNERS

    return sorted(PLANNERS)


def required_engines() -> list[str]:
    """The registered engines `before.json` measured."""
    measured = {engine for _, engine, _ in pairs(before())}
    return [engine for engine in registered_engines() if engine in measured]


def strict_scenarios() -> list[str]:
    found = []
    for folder in sorted(SCENARIOS.iterdir()):
        schedule = folder / "schedule.json"
        if schedule.is_file() and read_json(schedule).get("policy", {}).get("mode") == "strict":
            found.append(folder.name)
    return found


def not_ok(data: dict[str, Any]) -> list[str]:
    return [
        f"{s} {e}: {entry.get('status')}"
        for s, e, entry in pairs(data)
        if entry.get("status") != "ok"
    ]


def sleep_enders(data: dict[str, Any]) -> list[str]:
    """The pairs of the strict scenarios whose `sleep_ends` is not 0."""
    strict = strict_scenarios()
    return [
        f"{s} {e}: {entry.get('quality', {}).get('sleep_ends')}"
        for s, e, entry in pairs(data)
        if s in strict and entry.get("quality", {}).get("sleep_ends") != 0
    ]


def verdict(experiment_id: str) -> Any:
    first = measure_path(experiment_id, "baseline")
    second = measure_path(experiment_id, "candidate")
    result = bench("compare", first, second, "--json")
    assert result.returncode == 0, described(result)
    return json.loads(result.stdout).get("verdict")


# --------------------------------------------------------------------------- strategies answer


def strategies_answer() -> dict[str, Any]:
    """`GET /api/meta/strategies` of the app on an empty temporary data folder."""
    import tempfile

    from fastapi.testclient import TestClient

    from clashpilot.api.app import create_app
    from clashpilot.settings import Settings

    with tempfile.TemporaryDirectory() as folder:
        data = Path(folder)
        settings = Settings(data_dir=data, frontend_dist=data / "no-dist")
        with TestClient(create_app(settings, clock=lambda: 1_790_000_000)) as client:
            response = client.get("/api/meta/strategies")
    assert response.status_code == 200, response.text
    answer: dict[str, Any] = response.json()
    return answer


def objective_fields() -> set[str]:
    import dataclasses

    from clashpilot.planning.objective import Objective

    return {field.name for field in dataclasses.fields(Objective)}


def loaded_constraints() -> dict[str, set[str]]:
    from clashpilot.planning.strategies import load_strategies

    return {key: set(strategy.constraints) for key, strategy in load_strategies().items()}


def reference_constraints() -> dict[str, set[str]]:
    """The constraints of each strategy of `strategies.json` at `REFERENCE`."""
    source = git_show(REFERENCE, STRATEGIES)
    assert source is not None, f"git cannot show {STRATEGIES} at {REFERENCE}"
    entries = json.loads(source)["strategies"]
    return {key: set(entry.get("constraints", [])) for key, entry in entries.items()}


def strategy_faults(
    answer: dict[str, Any],
    fields: set[str],
    constraints: dict[str, set[str]],
    reference: dict[str, set[str]],
) -> list[str]:
    """What makes the strategies answer fail the guarantee; empty when it holds."""
    faults = []
    listed = answer.get("strategies")
    if not isinstance(listed, list):
        return ["the answer holds no `strategies` list"]
    keys = [item.get("key") for item in listed]
    if sorted(keys) != sorted(reference):
        faults.append(f"the answer lists {sorted(map(str, keys))}, not {sorted(reference)}")
    for item in listed:
        weights = item.get("weights")
        unknown = sorted(set(weights) - fields) if isinstance(weights, dict) else ["(no mapping)"]
        if unknown:
            faults.append(f"{item.get('key')}: weights {unknown} are not fields of Objective")
    for key, expected in reference.items():
        if constraints.get(key) != expected:
            faults.append(f"{key}: constraints {constraints.get(key)} instead of {expected}")
    return faults


# --------------------------------------------------------------------------- pinned values


def spellings(value: Any) -> list[str]:
    """The ways an entry may write a value."""
    texts = [str(value)]
    if isinstance(value, int) and not isinstance(value, bool):
        texts += [f"{value:_}", f"{value:,}"]
    if isinstance(value, float) and value.is_integer():
        texts.append(str(int(value)))
    return texts


def lists(entries: list[str], *needles: list[str]) -> bool:
    """One entry holds, for each group of spellings, at least one of them."""
    return any(all(any(text in entry for text in group) for group in needles) for entry in entries)


def window_start(old: str, records: list[str | None], new: str) -> str:
    """`old`, or the latest of the other records git added after `old` and no later than `new`."""
    start = old
    for added in records:
        if added is not None and inside(added, start, new):
            start = added
    return start


def other_records(experiment_id: str = EXPERIMENT_ID) -> list[str | None]:
    """The commits that added the experiment files of the ids other than `experiment_id`."""
    return [
        added_commit(experiment_file(path.stem))
        for path in sorted(EXPERIMENTS.glob("*.json"))
        if path.stem != experiment_id
    ]


def window() -> tuple[str, str, list[str]]:
    """The two commits of the kept experiment and the entries that list its changed values."""
    new = added_commit(experiment_file(EXPERIMENT_ID)) or "HEAD"
    old = window_start(measure_commit(EXPERIMENT_ID, "baseline"), other_records(), new)
    return old, new, pinned_entries()


_READER = """
import dataclasses, json, sys
root = sys.argv[1]
sys.path.insert(0, root)
import clashpilot
assert clashpilot.__file__.startswith(root), clashpilot.__file__
from clashpilot.planning.objective import Objective
from clashpilot.planning.service import DEFAULT_OBJECTIVE
fields = {}
for field in dataclasses.fields(Objective):
    fields[field.name] = None if field.default is dataclasses.MISSING else field.default
print(json.dumps({"default": dataclasses.asdict(DEFAULT_OBJECTIVE), "fields": fields}))
"""

_OBJECTIVES: dict[str, dict[str, dict[str, Any]]] = {}


def objective_at(commit: str, scratch: Path) -> dict[str, dict[str, Any]]:
    """`DEFAULT_OBJECTIVE` (as weights) and the `Objective` field defaults of the code at
    `commit`, imported from a `git archive` copy in a separate process."""
    key = resolved(commit)
    if key in _OBJECTIVES:
        return _OBJECTIVES[key]
    archived = subprocess.run(
        ["git", "archive", "--format=tar", key, SOURCE],
        cwd=ROOT,
        capture_output=True,
        timeout=19,
        check=False,
    )
    assert archived.returncode == 0, archived.stderr.decode("utf-8", "replace")
    target = scratch / key
    with tarfile.open(fileobj=io.BytesIO(archived.stdout)) as archive:
        archive.extractall(target, filter="data")
    root = target / "backend" / "src"
    done = run([sys.executable, "-c", _READER, str(root)], root)
    assert done.returncode == 0, described(done)
    found: dict[str, dict[str, Any]] = json.loads(done.stdout)
    _OBJECTIVES[key] = found
    return found


def unlisted_values(
    old: dict[str, Any], new: dict[str, Any], entries: list[str], owner: str | None = None
) -> list[str]:
    """The names whose value differs, appears or is gone that no entry names with their values
    (and with `owner` when given)."""
    unlisted = []
    for name in sorted(set(old) | set(new)):
        if name in old and name in new and old[name] == new[name]:
            continue
        needles = [[name]] if owner is None else [[owner], [name]]
        for side in (old, new):
            if name in side and side[name] is not None:
                needles.append(spellings(side[name]))
        if not lists(entries, *needles):
            unlisted.append(f"{name}: {old.get(name, 'absent')!r} -> {new.get(name, 'absent')!r}")
    return unlisted


def strategies_digest(commit: str) -> str | None:
    source = git_show(commit, STRATEGIES)
    if source is None:
        return None
    canonical = json.dumps(
        json.loads(source), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def unlisted_strategies_digest(old: str | None, new: str | None, entries: list[str]) -> list[str]:
    if old == new:
        return []
    needles = [[text] for text in (old, new) if text is not None]
    return [] if lists(entries, *needles) else [f"{old} -> {new}"]


def docstring_ids(tree: ast.AST) -> set[int]:
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    return {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, owners) and node.body and isinstance(node.body[0], ast.Expr)
    }


def digest_texts(source: str | None) -> set[str]:
    """The string constants of a test source that are a sha256 digest, docstrings aside."""
    if source is None:
        return set()
    tree = ast.parse(source)
    docstrings = docstring_ids(tree)
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
        and DIGEST.fullmatch(node.value)
    }


def unlisted_digests(old: set[str], new: set[str], entries: list[str]) -> list[str]:
    """The digests gone from `old` that no entry holds with one of those `new` gained."""
    gained = sorted(new - old)
    needles = [gained] if gained else []
    return [text for text in sorted(old - new) if not lists(entries, [text], *needles)]


def literal_counts(source: str | None) -> Counter[tuple[str, Any]]:
    """The numbers and texts of a test source with their repeats; booleans, None and docstrings
    aside."""
    found: Counter[tuple[str, Any]] = Counter()
    if source is None:
        return found
    tree = ast.parse(source)
    docstrings = docstring_ids(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or id(node) in docstrings:
            continue
        value = node.value
        if isinstance(value, bool) or not isinstance(value, int | float | str):
            continue
        found[(type(value).__name__, value)] += 1
    return found


def unlisted_literals(
    old: Counter[tuple[str, Any]], new: Counter[tuple[str, Any]], entries: list[str]
) -> list[Any]:
    """The literals whose count dropped that no entry holds with one of the literals that grew."""
    gained = sorted({text for _, value in (new - old) for text in spellings(value)})
    needles = [gained] if gained else []
    dropped = sorted(old - new, key=repr)
    return [value for _, value in dropped if not lists(entries, spellings(value), *needles)]


# --------------------------------------------------------------------------- helper witnesses


def test_the_measure_readers_read_before_json() -> None:
    reference = before()
    assert len(reference["scenarios"]) == TEN
    assert set(required_engines()) == {"baseline", "rollout", "cpsat", "auto"}
    assert uncovered(reference, required_engines()) == []
    assert pass_counts(reference)[(SCENARIO, "rollout")] == 3


def test_the_experiment_readers_read_the_recorded_experiments() -> None:
    assert experiment(KEPT)["theme"] == "solver"
    assert kept(ABANDONED) is False
    assert kept(KEPT) is True
    for role in ("baseline", "candidate"):
        assert uncovered(measure(KEPT, role), required_engines()) == []
        assert outside_passes(measure(KEPT, role)) == {}
    assert len(uncovered(measure(ABANDONED, "candidate"), required_engines())) == 20
    assert pinned_entries(ABANDONED) == []
    with pytest.raises(AssertionError, match="has not been recorded"):
        experiment("never-recorded")


def test_the_entry_readers_answer_otherwise_on_a_broken_measure() -> None:
    candidate = measure(KEPT, "candidate")
    assert not_ok(candidate) == []
    assert sleep_enders(candidate) == []
    broken = json.loads(json.dumps(candidate))
    entry = broken["scenarios"][SCENARIO]["engines"]["rollout"]
    entry["quality"]["sleep_ends"] = 1
    entry["seconds"]["passes"] = [1.0] * 5
    assert sleep_enders(broken) == [f"{SCENARIO} rollout: 1"]
    assert outside_passes(broken) == {f"{SCENARIO} rollout": 5}
    entry["status"] = "error"
    assert not_ok(broken) == [f"{SCENARIO} rollout: error"]


def test_the_verdict_reader_recomputes_the_recorded_verdicts() -> None:
    assert verdict(KEPT) == "keep"
    assert verdict(ABANDONED) == "abandon"


def test_the_strict_reading_sees_home_small_strict() -> None:
    found = strict_scenarios()
    assert SCENARIO in found
    assert "home-small-progress" not in found


def test_the_check_command_runs_on_an_empty_folder(tmp_path: Path) -> None:
    result = bench("experiments", "--check", "--dir", tmp_path)
    assert result.returncode == 0, described(result)


def test_the_strategies_reader_refuses_a_broken_answer() -> None:
    answer = strategies_answer()
    fields = objective_fields()
    constraints = loaded_constraints()
    reference = reference_constraints()
    assert len(reference) == TEN
    assert reference["finish_th"] == {"town_hall_last"}
    assert reference["war_cwl"] == {"war_windows"}
    assert reference["custom_goal"] == {"goal"}
    assert strategy_faults(answer, fields, constraints, reference) == []
    unknown = json.loads(json.dumps(answer))
    unknown["strategies"][0]["weights"]["bogus"] = 1.0
    assert len(strategy_faults(unknown, fields, constraints, reference)) == 1
    lost = {"strategies": answer["strategies"][1:]}
    assert len(strategy_faults(lost, fields, constraints, reference)) == 1
    moved = {**constraints, "finish_th": set()}
    assert len(strategy_faults(answer, fields, moved, reference)) == 1


def test_the_git_readers_read_the_history() -> None:
    assert added_commit(experiment_file(KEPT)) == RECORDED_BOUND
    assert added_commit(experiment_file("never-recorded")) is None
    assert RECORDED_BOUND in [resolved(c) for c in other_records() if c is not None]
    assert changed_tests(RECORDED_BOUND, RECORDED_BOUND) == []
    assert frozen(STRICT_PROBES[0]) and frozen(SIMULATOR_TEST)
    assert not frozen("backend/tests/unit/test_planning_objective.py")
    assert digest_texts(git_show(RECORDED_BOUND, "backend/tests/never_written.py")) == set()


def test_the_window_reader_finds_a_record_inside_a_copied_baseline_window() -> None:
    old = measure_commit(ABANDONED, "baseline")
    new = added_commit(experiment_file(ABANDONED))
    assert new is not None
    assert inside(RECORDED_BOUND, old, new)
    assert not inside(RECORDED_BOUND, RECORDED_BOUND, new)
    assert window_start(old, [RECORDED_BOUND], new) == RECORDED_BOUND
    assert window_start(old, [None, RECORDED_BOUND], "HEAD") == RECORDED_BOUND
    assert window_start(old, [None], new) == old
    assert resolved(window_start(old, other_records(ABANDONED), new)) == RECORDED_BOUND


def test_the_objective_reader_reads_the_code_of_a_commit(tmp_path: Path) -> None:
    present = objective_at(REFERENCE, tmp_path)
    assert present == {"default": PRESENT_DEFAULT, "fields": PRESENT_FIELDS}
    earlier = objective_at(f"{TIME_ONLY}~1", tmp_path)
    later = objective_at(TIME_ONLY, tmp_path)
    assert later == present
    gone = unlisted_values(earlier["fields"], later["fields"], [])
    assert len(gone) == 1
    name = next(iter(set(earlier["fields"]) - set(later["fields"])))
    old_value = earlier["fields"][name]
    assert unlisted_values(earlier["fields"], later["fields"], [f"{name} removed"]) == gone
    removed = [f"Objective.{name} (default {old_value}) removed"]
    assert unlisted_values(earlier["fields"], later["fields"], removed) == []
    weights = unlisted_values(earlier["default"], later["default"], removed, "DEFAULT_OBJECTIVE")
    assert len(weights) == 1
    old_weight = earlier["default"][name]
    listed = [f"DEFAULT_OBJECTIVE.{name} {old_weight} removed"]
    assert unlisted_values(earlier["default"], later["default"], listed, "DEFAULT_OBJECTIVE") == []


def test_the_value_reader_wants_both_values() -> None:
    old = dict(PRESENT_DEFAULT)
    new = {**old, "idle": 0.05, "finish": 0.3}
    assert unlisted_values(old, old, []) == []
    assert len(unlisted_values(old, new, [], "DEFAULT_OBJECTIVE")) == 2
    half = ["DEFAULT_OBJECTIVE idle 0.1 -> 0.05"]
    assert unlisted_values(old, new, half, "DEFAULT_OBJECTIVE") == ["finish: 'absent' -> 0.3"]
    full = [*half, "DEFAULT_OBJECTIVE finish added at 0.3"]
    assert unlisted_values(old, new, full, "DEFAULT_OBJECTIVE") == []
    assert unlisted_values(old, new, ["idle 0.1 -> 0.05", "finish 0.3"], "DEFAULT_OBJECTIVE") != []
    assert unlisted_values(old, new, ["idle 0.1 -> 0.2", "finish 0.3"]) == ["idle: 0.1 -> 0.05"]
    assert unlisted_values({"value": 1.0}, {"value": 2.0}, ["value 1 -> 2"]) == []


def test_the_strategies_digest_reader_reads_the_time_only_change() -> None:
    old = strategies_digest(f"{TIME_ONLY}~1")
    new = strategies_digest(TIME_ONLY)
    assert old == OLD_STRATEGIES
    assert new == NEW_STRATEGIES
    assert strategies_digest(REFERENCE) == NEW_STRATEGIES
    assert unlisted_strategies_digest(new, new, []) == []
    assert unlisted_strategies_digest(old, new, []) == [f"{old} -> {new}"]
    assert unlisted_strategies_digest(old, new, [f"strategies.json {old}"]) != []
    assert unlisted_strategies_digest(old, new, [f"strategies.json {old} -> {new}"]) == []
    old_digests = digest_texts(git_show(f"{TIME_ONLY}~1", STRICT_PROBES[0]))
    new_digests = digest_texts(git_show(TIME_ONLY, STRICT_PROBES[0]))
    assert STRICT_PROBES[0] in changed_tests(f"{TIME_ONLY}~1", TIME_ONLY)
    assert unlisted_digests(old_digests, new_digests, []) == [OLD_STRATEGIES]
    listed = [f"STRATEGIES_SHA256: {OLD_STRATEGIES} -> {NEW_STRATEGIES}"]
    assert unlisted_digests(old_digests, new_digests, listed) == []


def test_the_digest_reader_tells_a_listed_change_from_an_unlisted_one() -> None:
    first, second = "a" * 64, "b" * 64
    source = f'def check():\n    """{first} in a docstring."""\n    return ["{{}}", "{"c" * 63}"]\n'
    old = digest_texts(source.replace("{}", first))
    new = digest_texts(source.replace("{}", second))
    assert old == {first}
    assert unlisted_digests(old, old, []) == []
    assert unlisted_digests(old, new, []) == [first]
    assert unlisted_digests(old, new, [f"seed 1 rollout: {first} -> other"]) == [first]
    assert unlisted_digests(old, new, [f"seed 1 rollout: {first} -> {second}"]) == []


def test_the_literal_reader_reads_a_number_dropped_from_a_frozen_test() -> None:
    before_it = f"{LITERAL_DROPPED}~1"
    assert SIMULATOR_TEST in changed_tests(before_it, LITERAL_DROPPED)
    old = literal_counts(git_show(before_it, SIMULATOR_TEST))
    new = literal_counts(git_show(LITERAL_DROPPED, SIMULATOR_TEST))
    dropped = unlisted_literals(old, new, [])
    assert DROPPED_NUMBER in dropped
    assert unlisted_literals(old, new, [f"{value!s} dropped" for value in dropped]) == []
    assert unlisted_literals(old, old, []) == []


def test_the_literal_reader_tells_a_listed_change_from_an_unlisted_one() -> None:
    source = 'def check():\n    """20 in a docstring."""\n    return [{text}, ("t1", 1), True]\n'
    old = literal_counts(source.format(text='"Inactivité 10 %"'))
    new = literal_counts(source.format(text='"Inactivité 5 %"'))
    assert old[("int", 20)] == 0 and old[("str", "t1")] == 1
    assert unlisted_literals(old, new, []) == ["Inactivité 10 %"]
    assert unlisted_literals(old, new, ["Inactivité 10 % dropped"]) == ["Inactivité 10 %"]
    assert unlisted_literals(old, new, ["Inactivité 10 % -> Inactivité 5 %"]) == []


# --------------------------------------------------------------------------- the experiment file


def test_the_experiment_file_exists_with_theme_objective() -> None:
    doc = experiment()
    assert doc.get("id") == EXPERIMENT_ID, doc.get("id")
    assert doc.get("theme") == THEME, doc.get("theme")


def test_the_experiments_check_exits_0() -> None:
    experiment()
    result = bench("experiments", "--check")
    assert result.returncode == 0, described(result)


@pytest.mark.parametrize("role", ["baseline", "candidate"])
def test_each_measure_covers_the_ten_scenarios_for_every_registered_engine(role: str) -> None:
    assert uncovered(measure(EXPERIMENT_ID, role), required_engines()) == []


@pytest.mark.parametrize("role", ["baseline", "candidate"])
def test_each_measure_is_a_one_pass_measure(role: str) -> None:
    data = measure(EXPERIMENT_ID, role)
    assert pass_counts(data), f"the `{role}` measure of {EXPERIMENT_ID} holds no pair"
    wrong = outside_passes(data)
    assert wrong == {}, f"`seconds.passes` must hold one to four values: {wrong}"


# --------------------------------------------------------------------------- kept or abandoned


def test_a_kept_experiment_has_a_keep_verdict_recomputed_by_compare() -> None:
    if not kept():
        pytest.skip(f"{EXPERIMENT_ID} is abandoned")
    assert verdict(EXPERIMENT_ID) == "keep"


def test_a_kept_experiment_has_only_ok_candidate_entries() -> None:
    if not kept():
        pytest.skip(f"{EXPERIMENT_ID} is abandoned")
    assert not_ok(measure(EXPERIMENT_ID, "candidate")) == []


def test_a_kept_experiment_ends_nothing_in_sleep_in_the_strict_scenarios() -> None:
    if not kept():
        pytest.skip(f"{EXPERIMENT_ID} is abandoned")
    assert sleep_enders(measure(EXPERIMENT_ID, "candidate")) == []


def test_an_abandoned_experiment_says_why_and_changes_no_pinned_value() -> None:
    doc = experiment()
    if kept():
        pytest.skip(f"{EXPERIMENT_ID} is kept")
    notes = doc.get("notes")
    assert isinstance(notes, str) and notes.strip(), "`notes` must say what was tried"
    assert doc.get("pinned_changes") == [], doc.get("pinned_changes")


# --------------------------------------------------------------------------- strategies


def test_the_strategies_answer_weights_objective_fields_and_keeps_the_constraints() -> None:
    faults = strategy_faults(
        strategies_answer(), objective_fields(), loaded_constraints(), reference_constraints()
    )
    assert faults == []
    experiment()


# --------------------------------------------------------------------------- pinned values


def test_a_kept_experiment_lists_every_changed_default_objective_weight(tmp_path: Path) -> None:
    if not kept():
        pytest.skip(f"{EXPERIMENT_ID} is abandoned")
    old, new, entries = window()
    first, second = objective_at(old, tmp_path), objective_at(new, tmp_path)
    unlisted = unlisted_values(first["default"], second["default"], entries, "DEFAULT_OBJECTIVE")
    assert unlisted == [], (
        f"changed DEFAULT_OBJECTIVE weights missing from pinned_changes: {unlisted}"
    )


def test_a_kept_experiment_lists_every_changed_objective_field(tmp_path: Path) -> None:
    if not kept():
        pytest.skip(f"{EXPERIMENT_ID} is abandoned")
    old, new, entries = window()
    first, second = objective_at(old, tmp_path), objective_at(new, tmp_path)
    unlisted = unlisted_values(first["fields"], second["fields"], entries)
    assert unlisted == [], f"changed Objective fields missing from pinned_changes: {unlisted}"


def test_a_kept_experiment_lists_a_changed_strategies_digest() -> None:
    if not kept():
        pytest.skip(f"{EXPERIMENT_ID} is abandoned")
    old, new, entries = window()
    unlisted = unlisted_strategies_digest(strategies_digest(old), strategies_digest(new), entries)
    assert unlisted == [], f"the strategies.json digest change is missing: {unlisted}"


def test_a_kept_experiment_lists_every_changed_digest_of_an_existing_test() -> None:
    if not kept():
        pytest.skip(f"{EXPERIMENT_ID} is abandoned")
    old, new, entries = window()
    unlisted = {}
    for path in changed_tests(old, new):
        texts = unlisted_digests(
            digest_texts(git_show(old, path)), digest_texts(git_show(new, path)), entries
        )
        if texts:
            unlisted[path] = texts
    assert unlisted == {}, f"changed pinned digests missing from pinned_changes: {unlisted}"


def test_a_kept_experiment_lists_every_changed_literal_of_a_frozen_test() -> None:
    if not kept():
        pytest.skip(f"{EXPERIMENT_ID} is abandoned")
    old, new, entries = window()
    unlisted = {}
    for path in changed_tests(old, new):
        if not frozen(path):
            continue
        values = unlisted_literals(
            literal_counts(git_show(old, path)), literal_counts(git_show(new, path)), entries
        )
        if values:
            unlisted[path] = values
    assert unlisted == {}, (
        f"changed pinned values of frozen tests missing from pinned_changes: {unlisted}"
    )
