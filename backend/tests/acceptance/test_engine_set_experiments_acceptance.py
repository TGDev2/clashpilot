"""Acceptance tests for T23: the `engine-set` and `default-budget` experiments (SPEC 4.6, ADR-T4).

Frozen with the task.

Guarantees:

- `docs/bench/experiments/engine-set.json` (use of each engine) and
  `docs/bench/experiments/default-budget.json` (default engine and computing budget) exist, of theme
  `objective`, and `node scripts/bench.mjs experiments --check` exits 0.
- The `baseline` measure of `engine-set` covers the ten scenarios for the four engines `baseline`,
  `rollout`, `cpsat` and `auto`, with the fingerprints of `docs/bench/before.json`, and its
  `candidate` measure covers the ten scenarios for every registered engine. The measures of
  `engine-set` and `default-budget` are one-pass measures: `seconds.passes` holds one value per
  scenario-engine pair, four at most for a remeasured pair.
- `notes` of `engine-set` names each of the four engines with its decision (kept or removed) and
  the measures it rests on. An engine is removed only if it is dominated: in the `baseline` measure
  of `engine-set`, some engine still registered is such that, on each of the ten scenarios, no
  quality, proof or time measure of the removed engine is better than its own, as `compare` reads
  "better".
- `engine-set` is a recorded decision, read in `notes` and not in `kept`: its `verdict` equals the
  verdict `compare` recomputes between its two measures and `kept` is true only if that verdict is
  `keep`; when no engine is removed, `candidate` holds the same measures as `baseline`, the verdict
  is `abandon` and `kept` is false.
- `GET /api/meta/engines` answers exactly the registered engines; `POST plans` without `engine`
  answers 201 with a registered engine; `POST plans` with a name that is not registered answers 422
  `unknown_engine`.
- The `baseline` and `candidate` measures of `default-budget` cover the ten scenarios for every
  registered engine. Kept (`kept: true`): the verdict recomputed by `compare` is `keep`, every entry
  of `candidate` has `status: "ok"` and `sleep_ends` is 0 there in the strict scenarios. Abandoned:
  `pinned_changes` is empty. Either way `notes` (a non-empty text) names the default engine of
  `POST plans`, the budgets tried and the measures the choice rests on.
- Every pinned value that changed (default engine, engine list, `PlannerConfig` defaults, texts) is
  listed in `pinned_changes` of the experiment that justifies it, with its old and new value.

Readings fixed here:

- The experiment files follow the shape of T02 (`planbench/experiments.py`): `baseline` and
  `candidate` are file names under `docs/bench/experiments/<id>/`, each a measure file
  `{"scenarios": {id: {"engines": {engine: entry}}}, "commit": ...}`; `verdict` is a text,
  `kept` a boolean, `pinned_changes` a list of texts, `notes` a text.
- "the ten scenarios": every scenario id of `docs/bench/before.json`; "with the fingerprints of
  `before.json`": for each pair the `fingerprint` of the same pair there (only asked of the
  `baseline` measure of `engine-set`, as the guarantee says).
- "the four engines": `baseline`, `rollout`, `cpsat`, `auto`. "every registered engine" and "the
  registered engines": the keys of `PLANNERS` after importing `clashpilot.planning`, when the test
  runs. An engine of the four absent from them is "removed".
- "one value per pair, four at most for a remeasured pair": `seconds.passes` holds between one and
  four values for every pair of the four measures.
- "the verdict recomputed by `compare`": `node scripts/bench.mjs compare <baseline> <candidate>
  --json` (key `verdict`).
- "dominated": for a removed engine R, some registered engine K is such that `compare` run on a
  `before` file holding, for each of the ten scenarios, the `baseline` entry of K and an `after`
  file holding the `baseline` entry of R (both under one engine key, same scenarios) reports no
  `improved` item and no `missing` one (a quality, proof or time measure of R better than K's is an
  `improved` item; a time counts as better only at half or less, the rule of `compare`).
- "names each of the four engines with its decision": `notes` writes each of the four names as a
  word (not inside a longer identifier), holds a word starting with `gard` (gardé, garder...) when
  an engine is kept and one starting with `retir` (retiré, retirer...) when one is removed. Which
  sentence ties a name to its decision, and the measures cited, are left to the human reader.
- "candidate holds the same measures as baseline": the `scenarios` of both files are equal.
- "names the default engine of `POST plans`": `notes` of `default-budget` writes, as a word, the
  `default` that `GET /api/meta/engines` answers when the test runs; the budgets tried and the
  measures are left to the human reader.
- The API guarantee is already true on the code the task starts from. Its tests first judge the
  answers, so a broken answer is named by its own assertion, then require the recorded experiment
  (`engine-set` for the engine list and the unknown names, `default-budget` for the default
  engine): they are red until the experiments are done. The app is `create_app` with a `Settings`
  on an empty temporary data folder; the plan of `POST plans` is computed on the fictional pack and
  export of the E09 test with `planner_overrides = {"solver_max_time_s": 1.0}` (the setting
  `CLASHPILOT_SOLVER_MAX_TIME_S` fills, so the default engine and profile stay the server's). "a
  name that is not registered": `no-such-engine` and every removed engine.
- "the strict scenarios": the scenarios whose `schedule.json` policy mode is `strict`.
- "every pinned value that changed ... of the experiment that justifies it": each experiment is
  read on its own window, `old` = the `commit` of its `baseline` measure (a copied measure keeps
  the commit it was taken on), `new` = the commit that added its file (`HEAD` while git does not
  hold it); when git added the file of another experiment (`docs/bench/experiments/<id>.json`)
  after `old` and no later than `new`, `old` is the latest such commit instead (what an earlier
  experiment changed is listed in its own file). Each value changed between `old` and `new` is held
  by one entry of that experiment's `pinned_changes`. A number is found written as Python prints
  it, with `_` or `,` between thousands, or (a float) without its `.0`.
  - The engine list and the default engine are the `engines` and `default` that
    `GET /api/meta/engines` answers, and the `PlannerConfig` defaults are the field defaults of
    `clashpilot.planning.registry.PlannerConfig`, each read by running `backend/src/clashpilot` as
    git holds it at the commit (`git archive` into a temporary folder, a separate Python process of
    the same interpreter, an app on an empty temporary data folder).
  - engine list: when it changed, one entry holds every name of the old list and every name of
    the new list.
  - default engine: when it changed, one entry holds `default` or `défaut` (case ignored), the old
    name and the new name.
  - `PlannerConfig`: a field whose default differs, appears or is gone is named in one entry that
    also holds its values (the name alone for a field without default).
  - texts: in each Python file of `backend/tests/acceptance` and each file of
    `frontend/src/acceptance` that exists at `old` and that git shows modified or deleted at `new`,
    the literal constants counted with their repeats: in Python texts and numbers (booleans, `None`
    and docstrings aside), in TypeScript the quoted texts outside comments. Each literal whose
    count dropped is an old value, held by one entry with one of the literals whose count grew in
    that file when any did. A text pinned elsewhere (the interface, `CLAUDE.md`) is only checked by
    the human reader.

Every helper that decides something is first checked on what the repository already holds:
`before.json` and the recorded experiments `base-policy` (abandoned) and `solver-bound` (kept) for
the measure and experiment readers, `before.json` again for the domination reader (an engine
dominates itself; `cpsat` does not dominate the faster `baseline`), the notes of `rollout-budget`
for the notes reader, `home-small-strict` for the strict reading, the answers of the present app
for the API readers (which refuse them once broken by hand), the history of the repository for the
git readers (the commit `8cfdaab` that registered `cpsat` and `auto` and made `auto` the default,
the commit `b81f24c` that changed a `PlannerConfig` default, the commit that recorded
`solver-bound` inside the window of `base-policy`, the commit `664d8a7` that dropped a text of a
frozen interface test and a number of the frozen simulator test) and an empty experiments folder
for the command runner.
"""

from __future__ import annotations

import ast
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
FIXTURES = ROOT / "backend" / "tests" / "fixtures"
PACK_FIXTURE = FIXTURES / "packs" / "fictional_pack_v1.json"
ENGINE_SET = "engine-set"
DEFAULT_BUDGET = "default-budget"
THEME = "objective"
SOURCE = "backend/src/clashpilot"
FROZEN_PYTHON = "backend/tests/acceptance/"
FROZEN_INTERFACE = "frontend/src/acceptance/"
FOUR = ("baseline", "rollout", "cpsat", "auto")
TEN = 10

# Witnesses read in the repository: an abandoned and a kept experiment of earlier tasks, the
# commit that recorded the kept one, an experiment whose notes keep and remove, the commit that
# registered cpsat and auto, the commit that changed a PlannerConfig default, and the commit that
# dropped literals of frozen tests.
ABANDONED = "base-policy"
KEPT = "solver-bound"
RECORDED_BOUND = "aa6e14aafdad6ae0e4e22a6c449892c2ad21f8e4"
BOTH_WORDS = "rollout-budget"
REFERENCE = "4bc65c8"
ENGINES_ADDED = "8cfdaab"
CONFIG_CHANGED = "b81f24c"
LITERAL_DROPPED = "664d8a76e7c4ae0306e9b964faebface4c797b12"
SIMULATOR_TEST = "backend/tests/acceptance/test_simulator_acceptance.py"
INTERFACE_TEST = "frontend/src/acceptance/BuilderBase.acceptance.test.tsx"
DROPPED_NUMBER = 70
DROPPED_TEXT = "Or des ouvriers"

SCENARIO = "home-small-strict"
PRESENT_CONFIG = {
    "profile": "fast",
    "seed": 42,
    "max_rollouts": 2000,
    "solver_window_days": 14,
    "solver_grid_s": 300,
    "solver_max_deterministic_time": 20.0,
    "solver_max_time_s": 60.0,
}

# The fictional village of the E09 test (`test_plan_api_acceptance.py`).
NOW = 1_792_872_000  # 2026-10-24T20:00:00Z
TAG = "#FICTIF23"
VILLAGE = "FICTIF23"
EXPORT = {
    "tag": TAG,
    "timestamp": NOW - 3600,
    "buildings": [
        {"data": 9000001, "lvl": 2},
        {"data": 9000002, "lvl": 1},
        {"data": 9000002, "lvl": 1},
        {"data": 9000003, "lvl": 1},
        {"data": 9000004, "lvl": 2},
    ],
    "units": [{"data": 9000007, "lvl": 1}],
    "heroes": [{"data": 9000006, "lvl": 1, "timer": 5000}],
}
PROFILE = {
    "tz": "Europe/Paris",
    "weekly": [{"weekday": None, "start": "23:00", "end": "07:00", "kind": "sleep"}],
    "exceptions": [],
    "policy": {"mode": "progress", "tolerance_minutes": 0, "max_logins_per_day": None},
}
SOLVER_LIMIT = {"solver_max_time_s": 1.0}


# --------------------------------------------------------------------------- command line


def run(arguments: list[str], cwd: Path, timeout: int = 19) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        arguments,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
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


def changed_frozen(old: str, new: str) -> list[str]:
    """The frozen test files at `old` that `new` modified or deleted."""
    names = git_lines(
        "diff",
        "--name-only",
        "--no-renames",
        "--diff-filter=MD",
        old,
        new,
        "--",
        FROZEN_PYTHON,
        FROZEN_INTERFACE,
    )
    return sorted(name for name in names if frozen(name))


def frozen(path: str) -> bool:
    if path.startswith(FROZEN_PYTHON):
        return path.endswith(".py")
    return path.startswith(FROZEN_INTERFACE) and path.endswith((".ts", ".tsx"))


# --------------------------------------------------------------------------- experiment files


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def before() -> dict[str, Any]:
    data: dict[str, Any] = read_json(BEFORE)
    return data


def experiment_file(experiment_id: str) -> str:
    return f"docs/bench/experiments/{experiment_id}.json"


def experiment(experiment_id: str) -> dict[str, Any]:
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


def kept(experiment_id: str) -> bool:
    value = experiment(experiment_id).get("kept")
    assert isinstance(value, bool), f"`kept` of the {experiment_id} experiment must be a boolean"
    return value


def notes(experiment_id: str) -> str:
    text = experiment(experiment_id).get("notes")
    assert isinstance(text, str) and text.strip(), (
        f"`notes` of {experiment_id} must be a non-empty text"
    )
    return text


def pinned_entries(experiment_id: str) -> list[str]:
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


def uncovered(data: dict[str, Any], engines: list[str], *, prints: bool) -> list[str]:
    """The pairs of `before.json` scenarios x `engines` absent from `data` (or, with `prints`,
    of another fingerprint than the same pair of `before.json`)."""
    reference = before()
    wrong: list[str] = []
    for scenario in reference["scenarios"]:
        for engine in engines:
            found = entry_of(data, scenario, engine)
            if found is None:
                wrong.append(f"{scenario} {engine}: absent")
                continue
            if not prints:
                continue
            expected = entry_of(reference, scenario, engine)
            if expected is None or found.get("fingerprint") != expected.get("fingerprint"):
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


def removed_engines() -> list[str]:
    registered = registered_engines()
    return [engine for engine in FOUR if engine not in registered]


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


def compared(first: Path, second: Path) -> dict[str, Any]:
    result = bench("compare", first, second, "--json")
    assert result.returncode == 0, described(result)
    answer: dict[str, Any] = json.loads(result.stdout)
    return answer


def verdict(experiment_id: str) -> Any:
    first = measure_path(experiment_id, "baseline")
    second = measure_path(experiment_id, "candidate")
    return compared(first, second).get("verdict")


# --------------------------------------------------------------------------- domination


def one_engine(data: dict[str, Any], engine: str) -> dict[str, Any]:
    """The entries of `engine` for the ten scenarios of `before.json`, under the key `engine`."""
    scenarios = {}
    for scenario in before()["scenarios"]:
        found = entry_of(data, scenario, engine)
        if found is not None:
            scenarios[scenario] = {"engines": {"engine": found}}
    return {"scenarios": scenarios}


def better_than(data: dict[str, Any], removed: str, keeper: str, scratch: Path) -> list[str]:
    """What `compare` finds better (or missing) in `removed` against `keeper` over the ten
    scenarios of `data`; empty when `keeper` dominates `removed`."""
    first = scratch / f"{keeper}-against-{removed}.json"
    second = scratch / f"{removed}-against-{keeper}.json"
    first.write_text(json.dumps(one_engine(data, keeper)), encoding="utf-8")
    second.write_text(json.dumps(one_engine(data, removed)), encoding="utf-8")
    answer = compared(first, second)
    found = [
        f"{i['scenario']} {i['metric']}: {i['before']} -> {i['after']}" for i in answer["improved"]
    ]
    found += [f"{i['scenario']}: missing" for i in answer["missing"]]
    found += [f"{i['scenario']}: not comparable" for i in answer["not_comparable"]]
    if len(one_engine(data, keeper)["scenarios"]) != TEN:
        found.append(f"{keeper} does not cover the ten scenarios")
    return found


def dominators(data: dict[str, Any], removed: str, engines: list[str], scratch: Path) -> list[str]:
    return [
        keeper
        for keeper in engines
        if keeper != removed and better_than(data, removed, keeper, scratch) == []
    ]


# --------------------------------------------------------------------------- notes


def named(text: str, word: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", text) is not None


def decision_word(text: str, stem: str) -> bool:
    return re.search(rf"(?<!\w){stem}\w*", text, re.IGNORECASE) is not None


def notes_faults(text: str, removed: list[str]) -> list[str]:
    """What the notes of `engine-set` miss; empty when they name the four engines and say the
    decisions the registry shows."""
    faults = [f"`{engine}` is not named" for engine in FOUR if not named(text, engine)]
    if len(removed) < len(FOUR) and not decision_word(text, "gard"):
        faults.append("no engine is said kept (gardé)")
    if removed and not decision_word(text, "retir"):
        faults.append(f"{removed} are not said removed (retiré)")
    return faults


# --------------------------------------------------------------------------- the app


def app_client(data: Path, overrides: dict[str, Any] | None = None) -> Any:
    from fastapi.testclient import TestClient

    from clashpilot.api.app import create_app
    from clashpilot.settings import Settings

    settings = Settings(
        data_dir=data, frontend_dist=data / "no-dist", planner_overrides=overrides or {}
    )
    return TestClient(create_app(settings, clock=lambda: NOW))


def engines_answer(data: Path) -> dict[str, Any]:
    with app_client(data) as client:
        response = client.get("/api/meta/engines")
    assert response.status_code == 200, response.text
    answer: dict[str, Any] = response.json()
    return answer


def engines_faults(answer: dict[str, Any], registered: list[str]) -> list[str]:
    listed = answer.get("engines")
    if not isinstance(listed, list):
        return ["the answer holds no `engines` list"]
    faults = []
    if sorted(map(str, listed)) != registered or len(set(map(str, listed))) != len(listed):
        faults.append(f"the answer lists {listed}, the registry holds {registered}")
    return faults


def prepared(client: Any) -> None:
    """Pack, export, manual input and schedule of the fictional village."""
    pack = json.loads(PACK_FIXTURE.read_text(encoding="utf-8"))
    assert client.post("/api/gamedata/packs", json=pack).status_code in (200, 201)
    assert client.put(f"/api/gamedata/packs/{pack['pack_id']}/active").status_code == 200
    imported = client.post(
        "/api/villages/import",
        content=json.dumps(EXPORT).encode("utf-8"),
        headers={"content-type": "application/json"},
    )
    assert imported.status_code in (200, 201), imported.text
    assert imported.json()["village_id"] == VILLAGE
    manual = client.put(f"/api/villages/{VILLAGE}/manual", json={"builders_total": 3})
    assert manual.status_code == 200, manual.text
    schedule = client.put(f"/api/villages/{VILLAGE}/schedule", json=PROFILE)
    assert schedule.status_code == 200, schedule.text


def plan_answer(data: Path, body: dict[str, Any]) -> tuple[int, Any]:
    with app_client(data, SOLVER_LIMIT) as client:
        prepared(client)
        response = client.post(f"/api/villages/{VILLAGE}/plans", json=body)
    return response.status_code, response.json()


def default_plan_faults(status: int, answer: Any, registered: list[str]) -> list[str]:
    if status != 201:
        return [f"POST plans without engine answered {status}: {answer}"]
    engine = answer.get("engine") if isinstance(answer, dict) else None
    return [] if engine in registered else [f"the plan engine {engine!r} is not registered"]


def unknown_engine_faults(status: int, answer: Any) -> list[str]:
    detail = answer.get("detail") if isinstance(answer, dict) else None
    code = detail.get("code") if isinstance(detail, dict) else None
    if status == 422 and code == "unknown_engine":
        return []
    return [f"answered {status} {code!r}"]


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


def other_records(experiment_id: str) -> list[str | None]:
    """The commits that added the experiment files of the ids other than `experiment_id`."""
    return [
        added_commit(experiment_file(path.stem))
        for path in sorted(EXPERIMENTS.glob("*.json"))
        if path.stem != experiment_id
    ]


def window(experiment_id: str) -> tuple[str, str, list[str]]:
    """The two commits of the experiment and the entries that list its changed values."""
    new = added_commit(experiment_file(experiment_id)) or "HEAD"
    old = window_start(measure_commit(experiment_id, "baseline"), other_records(experiment_id), new)
    return old, new, pinned_entries(experiment_id)


_READER = """
import dataclasses, json, pathlib, sys, tempfile
root = sys.argv[1]
sys.path.insert(0, root)
import clashpilot
assert clashpilot.__file__.startswith(root), clashpilot.__file__
from fastapi.testclient import TestClient
from clashpilot.api.app import create_app
from clashpilot.settings import Settings
from clashpilot.planning.registry import PlannerConfig
with tempfile.TemporaryDirectory() as folder:
    data = pathlib.Path(folder)
    settings = Settings(data_dir=data, frontend_dist=data / "no-dist")
    with TestClient(create_app(settings, clock=lambda: 1_790_000_000)) as client:
        response = client.get("/api/meta/engines")
assert response.status_code == 200, response.text
answer = response.json()
listed = answer.get("engines") if isinstance(answer, dict) else answer
engines = sorted(item if isinstance(item, str) else item["key"] for item in listed)
default = answer.get("default") if isinstance(answer, dict) else None
config = {}
for field in dataclasses.fields(PlannerConfig):
    config[field.name] = None if field.default is dataclasses.MISSING else field.default
print(json.dumps({"engines": engines, "default": default, "config": config}))
"""

_PINNED: dict[str, dict[str, Any]] = {}


def pinned_at(commit: str, scratch: Path) -> dict[str, Any]:
    """The engines and default engine `GET /api/meta/engines` answers and the `PlannerConfig`
    defaults, for the code at `commit`, run from a `git archive` copy in a separate process."""
    key = resolved(commit)
    if key in _PINNED:
        return _PINNED[key]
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
    done = run([sys.executable, "-c", _READER, str(root)], root, timeout=60)
    assert done.returncode == 0, described(done)
    found: dict[str, Any] = json.loads(done.stdout)
    _PINNED[key] = found
    return found


def unlisted_engines(old: list[str], new: list[str], entries: list[str]) -> list[str]:
    if sorted(old) == sorted(new):
        return []
    needles = [[name] for name in sorted(set(old) | set(new))]
    return [] if lists(entries, *needles) else [f"{old} -> {new}"]


def unlisted_default(old: str | None, new: str | None, entries: list[str]) -> list[str]:
    if old == new:
        return []
    lowered = [entry.lower() for entry in entries]
    needles = [["default", "défaut"]] + [[name] for name in (old, new) if name is not None]
    return [] if lists(lowered, *needles) else [f"{old} -> {new}"]


def unlisted_values(old: dict[str, Any], new: dict[str, Any], entries: list[str]) -> list[str]:
    """The names whose value differs, appears or is gone that no entry names with their values."""
    unlisted = []
    for name in sorted(set(old) | set(new)):
        if name in old and name in new and old[name] == new[name]:
            continue
        needles = [[name]]
        for side in (old, new):
            if name in side and side[name] is not None:
                needles.append(spellings(side[name]))
        if not lists(entries, *needles):
            unlisted.append(f"{name}: {old.get(name, 'absent')!r} -> {new.get(name, 'absent')!r}")
    return unlisted


def docstring_ids(tree: ast.AST) -> set[int]:
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    return {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, owners) and node.body and isinstance(node.body[0], ast.Expr)
    }


def python_literals(source: str) -> Counter[tuple[str, Any]]:
    found: Counter[tuple[str, Any]] = Counter()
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


_TS_TOKENS = re.compile(
    r"\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`|//[^\n]*|/\*.*?\*/",
    re.DOTALL,
)


def interface_literals(source: str) -> Counter[tuple[str, Any]]:
    """The quoted texts of a TypeScript source, comments and templates holding `${` aside."""
    found: Counter[tuple[str, Any]] = Counter()
    for match in _TS_TOKENS.finditer(source):
        token = match.group(0)
        if token.startswith(("//", "/*")) or "${" in token:
            continue
        found[("str", token[1:-1])] += 1
    return found


def literal_counts(path: str, source: str | None) -> Counter[tuple[str, Any]]:
    """The literals of a frozen test source with their repeats."""
    if source is None:
        return Counter()
    return python_literals(source) if path.endswith(".py") else interface_literals(source)


def unlisted_literals(
    old: Counter[tuple[str, Any]], new: Counter[tuple[str, Any]], entries: list[str]
) -> list[Any]:
    """The literals whose count dropped that no entry holds with one of the literals that grew."""
    gained = sorted({text for _, value in (new - old) for text in spellings(value)})
    needles = [gained] if gained else []
    dropped = sorted(old - new, key=repr)
    return [value for _, value in dropped if not lists(entries, spellings(value), *needles)]


def unlisted_changes(experiment_id: str, scratch: Path) -> list[str]:
    """Every pinned value changed in the window of `experiment_id` that its entries miss."""
    old, new, entries = window(experiment_id)
    first, second = pinned_at(old, scratch), pinned_at(new, scratch)
    unlisted = [
        f"engine list {text}"
        for text in unlisted_engines(first["engines"], second["engines"], entries)
    ]
    unlisted += [
        f"default engine {text}"
        for text in unlisted_default(first["default"], second["default"], entries)
    ]
    unlisted += [
        f"PlannerConfig {text}"
        for text in unlisted_values(first["config"], second["config"], entries)
    ]
    for path in changed_frozen(old, new):
        values = unlisted_literals(
            literal_counts(path, git_show(old, path)),
            literal_counts(path, git_show(new, path)),
            entries,
        )
        unlisted += [f"{path}: {value!r}" for value in values]
    return unlisted


# --------------------------------------------------------------------------- helper witnesses


def test_the_measure_readers_read_before_json() -> None:
    reference = before()
    assert len(reference["scenarios"]) == TEN
    assert {engine for _, engine, _ in pairs(reference)} == set(FOUR)
    assert uncovered(reference, list(FOUR), prints=True) == []
    assert pass_counts(reference)[(SCENARIO, "rollout")] == 3
    assert outside_passes(reference) == {}


def test_the_experiment_readers_read_the_recorded_experiments() -> None:
    assert experiment(KEPT)["theme"] == "solver"
    assert kept(ABANDONED) is False
    assert kept(KEPT) is True
    for role in ("baseline", "candidate"):
        assert uncovered(measure(KEPT, role), list(FOUR), prints=True) == []
        assert uncovered(measure(KEPT, role), list(FOUR), prints=False) == []
        assert outside_passes(measure(KEPT, role)) == {}
    assert len(uncovered(measure(ABANDONED, "candidate"), list(FOUR), prints=False)) == 20
    assert pinned_entries(ABANDONED) == []
    assert notes(KEPT)
    with pytest.raises(AssertionError, match="has not been recorded"):
        experiment("never-recorded")


def test_the_coverage_reader_refuses_another_fingerprint() -> None:
    broken = json.loads(json.dumps(before()))
    broken["scenarios"][SCENARIO]["engines"]["auto"]["fingerprint"] = "0" * 64
    assert uncovered(broken, list(FOUR), prints=True) == [
        f"{SCENARIO} auto: fingerprint differs from before.json"
    ]
    assert uncovered(broken, list(FOUR), prints=False) == []
    del broken["scenarios"][SCENARIO]["engines"]["cpsat"]
    assert f"{SCENARIO} cpsat: absent" in uncovered(broken, list(FOUR), prints=False)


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


def test_the_domination_reader_reads_before_json(tmp_path: Path) -> None:
    reference = before()
    for engine in FOUR:
        assert better_than(reference, engine, engine, tmp_path) == []
    faster = better_than(reference, "baseline", "cpsat", tmp_path)
    assert any("seconds.median" in item for item in faster), faster
    assert "baseline" not in dominators(reference, "baseline", ["cpsat", "baseline"], tmp_path)
    assert "cpsat" not in dominators(reference, "baseline", ["cpsat"], tmp_path)
    short = json.loads(json.dumps(reference))
    del short["scenarios"][SCENARIO]["engines"]["auto"]
    assert better_than(short, "rollout", "auto", tmp_path) != []


def test_the_strict_reading_sees_home_small_strict() -> None:
    found = strict_scenarios()
    assert SCENARIO in found
    assert "home-small-progress" not in found


def test_the_check_command_runs_on_an_empty_folder(tmp_path: Path) -> None:
    result = bench("experiments", "--check", "--dir", tmp_path)
    assert result.returncode == 0, described(result)


def test_the_notes_reader_reads_recorded_notes() -> None:
    text = notes(BOTH_WORDS)
    assert notes_faults(text, []) == []
    assert notes_faults(text, ["baseline"]) == []
    assert notes_faults(notes(KEPT), ["baseline"]) == ["['baseline'] are not said removed (retiré)"]
    assert notes_faults("`rollout`, `cpsat` et `auto` gardés", []) == ["`baseline` is not named"]
    assert notes_faults("baseline_policy, rollout, cpsat, auto gardés", []) == [
        "`baseline` is not named"
    ]
    assert named("le moteur `auto` est gardé", "auto")
    assert not named("auto_winner", "auto")


def test_the_engines_reader_refuses_a_broken_answer(tmp_path: Path) -> None:
    answer = engines_answer(tmp_path)
    registered = registered_engines()
    assert engines_faults(answer, registered) == []
    assert answer.get("default") in registered
    assert len(engines_faults({**answer, "engines": answer["engines"][1:]}, registered)) == 1
    doubled = {**answer, "engines": [*answer["engines"], "auto"]}
    assert len(engines_faults(doubled, registered)) == 1
    assert engines_faults({"default": "auto"}, registered) != []


def test_the_plan_readers_refuse_a_broken_answer() -> None:
    registered = registered_engines()
    assert default_plan_faults(201, {"engine": "auto"}, registered) == []
    assert default_plan_faults(201, {"engine": "gone"}, registered) != []
    assert default_plan_faults(409, {"detail": {"code": "missing_input"}}, registered) != []
    assert unknown_engine_faults(422, {"detail": {"code": "unknown_engine"}}) == []
    assert unknown_engine_faults(422, {"detail": {"code": "invalid_request"}}) != []
    assert unknown_engine_faults(201, {"engine": "auto"}) != []


def test_the_git_readers_read_the_history() -> None:
    assert added_commit(experiment_file(KEPT)) == RECORDED_BOUND
    assert added_commit(experiment_file("never-recorded")) is None
    assert RECORDED_BOUND in [resolved(c) for c in other_records(ENGINE_SET) if c is not None]
    assert changed_frozen(RECORDED_BOUND, RECORDED_BOUND) == []
    assert frozen(SIMULATOR_TEST) and frozen(INTERFACE_TEST)
    assert not frozen("backend/tests/unit/test_planning_objective.py")
    assert not frozen("frontend/src/pages/NowPage.test.tsx")
    assert set(changed_frozen(f"{LITERAL_DROPPED}~1", LITERAL_DROPPED)) >= {
        SIMULATOR_TEST,
        INTERFACE_TEST,
    }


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


def test_the_pinned_reader_reads_the_code_of_a_commit(tmp_path: Path) -> None:
    present = pinned_at(REFERENCE, tmp_path)
    assert present == {"engines": sorted(FOUR), "default": "auto", "config": PRESENT_CONFIG}
    earlier = pinned_at(f"{ENGINES_ADDED}~1", tmp_path)
    later = pinned_at(ENGINES_ADDED, tmp_path)
    assert earlier["engines"] == ["baseline", "rollout"]
    assert later["engines"] == sorted(FOUR)
    assert earlier["default"] == "rollout" and later["default"] == "auto"


def test_the_pinned_reader_reads_a_changed_planner_config_default(tmp_path: Path) -> None:
    widened = pinned_at(CONFIG_CHANGED, tmp_path)["config"]
    narrow = pinned_at(f"{CONFIG_CHANGED}~1", tmp_path)["config"]
    assert unlisted_values(narrow, widened, []) == ["solver_window_days: 14 -> 28"]
    assert unlisted_values(narrow, widened, ["solver_window_days 14 -> 28"]) == []


def test_the_engine_list_and_default_readers_want_both_values() -> None:
    old, new = ["baseline", "rollout"], sorted(FOUR)
    assert unlisted_engines(new, new, []) == []
    assert unlisted_engines(old, new, []) != []
    assert unlisted_engines(old, new, ["moteurs : cpsat et auto ajoutés"]) != []
    assert (
        unlisted_engines(
            old, new, ["PLANNERS: baseline, rollout -> auto, baseline, cpsat, rollout"]
        )
        == []
    )
    assert unlisted_engines(new, ["auto", "cpsat", "rollout"], ["moteur baseline retiré"]) != []
    full = ["PLANNERS : auto, baseline, cpsat, rollout -> auto, cpsat, rollout"]
    assert unlisted_engines(new, ["auto", "cpsat", "rollout"], full) == []
    assert unlisted_default("auto", "auto", []) == []
    assert unlisted_default("rollout", "auto", ["PLANNERS: rollout -> auto"]) != []
    assert unlisted_default("rollout", "auto", ["moteur par défaut : rollout -> auto"]) == []
    assert unlisted_default("auto", "cpsat", ["Default engine auto -> cpsat"]) == []


def test_the_value_reader_wants_both_values() -> None:
    old = dict(PRESENT_CONFIG)
    new = {**old, "max_rollouts": 1000, "solver_max_time_s": 30.0}
    assert unlisted_values(old, old, []) == []
    assert len(unlisted_values(old, new, [])) == 2
    half = ["PlannerConfig.max_rollouts 2000 -> 1000"]
    assert unlisted_values(old, new, half) == ["solver_max_time_s: 60.0 -> 30.0"]
    full = [*half, "solver_max_time_s 60 -> 30"]
    assert unlisted_values(old, new, full) == []
    assert unlisted_values(old, new, ["max_rollouts 1000", "solver_max_time_s 60 -> 30"]) != []
    assert unlisted_values(old, new, ["max_rollouts 2_000 -> 1_000", *full[1:]]) == []


def test_the_literal_reader_reads_literals_dropped_from_frozen_tests() -> None:
    before_it = f"{LITERAL_DROPPED}~1"
    for path, value in ((SIMULATOR_TEST, DROPPED_NUMBER), (INTERFACE_TEST, DROPPED_TEXT)):
        old = literal_counts(path, git_show(before_it, path))
        new = literal_counts(path, git_show(LITERAL_DROPPED, path))
        dropped = unlisted_literals(old, new, [])
        assert value in dropped, path
        grown = sorted(str(item) for _, item in new - old)
        target = grown[0] if grown else ""
        assert unlisted_literals(old, new, [f"{item!s} -> {target}" for item in dropped]) == []
        assert unlisted_literals(old, old, []) == []


def test_the_literal_reader_tells_a_listed_change_from_an_unlisted_one() -> None:
    python = 'def check():\n    """20 in a docstring."""\n    return [{text}, ("t1", 1), True]\n'
    old = literal_counts("a.py", python.format(text='"rollout"'))
    new = literal_counts("a.py", python.format(text='"cpsat"'))
    assert old[("int", 20)] == 0 and old[("str", "t1")] == 1
    assert unlisted_literals(old, new, []) == ["rollout"]
    assert unlisted_literals(old, new, ["rollout dropped"]) == ["rollout"]
    assert unlisted_literals(old, new, ["rollout -> cpsat"]) == []
    interface = '// "commented"\n/* "block" */\nconst a = {text};\nconst b = `x`;\n'
    first = literal_counts("a.tsx", interface.format(text='"baseline"'))
    second = literal_counts("a.tsx", interface.format(text="'rollout'"))
    assert first == Counter({("str", "baseline"): 1, ("str", "x"): 1})
    assert unlisted_literals(first, second, []) == ["baseline"]
    assert unlisted_literals(first, second, ["engine baseline -> rollout"]) == []


# --------------------------------------------------------------------------- the experiment files


@pytest.mark.parametrize("experiment_id", [ENGINE_SET, DEFAULT_BUDGET])
def test_the_experiment_file_exists_with_theme_objective(experiment_id: str) -> None:
    doc = experiment(experiment_id)
    assert doc.get("id") == experiment_id, doc.get("id")
    assert doc.get("theme") == THEME, doc.get("theme")


def test_the_experiments_check_exits_0() -> None:
    experiment(ENGINE_SET)
    experiment(DEFAULT_BUDGET)
    result = bench("experiments", "--check")
    assert result.returncode == 0, described(result)


@pytest.mark.parametrize("experiment_id", [ENGINE_SET, DEFAULT_BUDGET])
@pytest.mark.parametrize("role", ["baseline", "candidate"])
def test_each_measure_is_a_one_pass_measure(experiment_id: str, role: str) -> None:
    data = measure(experiment_id, role)
    assert pass_counts(data), f"the `{role}` measure of {experiment_id} holds no pair"
    wrong = outside_passes(data)
    assert wrong == {}, f"`seconds.passes` must hold one to four values: {wrong}"


# --------------------------------------------------------------------------- engine-set


def test_the_engine_set_baseline_covers_the_four_engines_with_the_before_fingerprints() -> None:
    assert uncovered(measure(ENGINE_SET, "baseline"), list(FOUR), prints=True) == []


def test_the_engine_set_candidate_covers_every_registered_engine() -> None:
    assert uncovered(measure(ENGINE_SET, "candidate"), registered_engines(), prints=False) == []


def test_the_engine_set_notes_name_the_four_engines_with_their_decision() -> None:
    assert notes_faults(notes(ENGINE_SET), removed_engines()) == []


def test_a_removed_engine_is_dominated_by_a_registered_one(tmp_path: Path) -> None:
    data = measure(ENGINE_SET, "baseline")
    registered = registered_engines()
    undominated = {
        engine: {keeper: better_than(data, engine, keeper, tmp_path) for keeper in registered}
        for engine in removed_engines()
        if not dominators(data, engine, registered, tmp_path)
    }
    assert undominated == {}, f"removed engines no registered engine dominates: {undominated}"


def test_the_engine_set_verdict_is_the_recomputed_one() -> None:
    recorded = experiment(ENGINE_SET).get("verdict")
    recomputed = verdict(ENGINE_SET)
    assert recorded == recomputed, f"recorded {recorded!r}, compare says {recomputed!r}"
    assert not kept(ENGINE_SET) or recomputed == "keep"


def test_without_removal_the_engine_set_candidate_is_the_baseline_and_is_abandoned() -> None:
    doc = experiment(ENGINE_SET)
    if removed_engines():
        pytest.skip(f"{removed_engines()} removed")
    baseline = measure(ENGINE_SET, "baseline")["scenarios"]
    candidate = measure(ENGINE_SET, "candidate")["scenarios"]
    assert candidate == baseline, "the candidate measure must hold the baseline measures"
    assert verdict(ENGINE_SET) == "abandon"
    assert doc.get("verdict") == "abandon"
    assert kept(ENGINE_SET) is False


def test_the_engine_set_lists_every_changed_pinned_value(tmp_path: Path) -> None:
    unlisted = unlisted_changes(ENGINE_SET, tmp_path)
    assert unlisted == [], f"changed pinned values missing from pinned_changes: {unlisted}"


# --------------------------------------------------------------------------- the API


def test_the_engines_route_answers_exactly_the_registered_engines(tmp_path: Path) -> None:
    faults = engines_faults(engines_answer(tmp_path), registered_engines())
    assert faults == []
    experiment(ENGINE_SET)


def test_a_plan_without_engine_is_created_with_a_registered_engine(tmp_path: Path) -> None:
    status, answer = plan_answer(tmp_path, {})
    assert default_plan_faults(status, answer, registered_engines()) == []
    experiment(DEFAULT_BUDGET)


def test_a_plan_with_an_unregistered_engine_is_a_422_unknown_engine(tmp_path: Path) -> None:
    faults = {}
    for index, name in enumerate(["no-such-engine", *removed_engines()]):
        status, answer = plan_answer(tmp_path / str(index), {"engine": name})
        found = unknown_engine_faults(status, answer)
        if found:
            faults[name] = found
    assert faults == {}
    experiment(ENGINE_SET)


# --------------------------------------------------------------------------- default-budget


@pytest.mark.parametrize("role", ["baseline", "candidate"])
def test_each_default_budget_measure_covers_every_registered_engine(role: str) -> None:
    data = measure(DEFAULT_BUDGET, role)
    assert uncovered(data, registered_engines(), prints=False) == []


def test_a_kept_default_budget_has_a_keep_verdict_recomputed_by_compare() -> None:
    if not kept(DEFAULT_BUDGET):
        pytest.skip(f"{DEFAULT_BUDGET} is abandoned")
    assert verdict(DEFAULT_BUDGET) == "keep"


def test_a_kept_default_budget_has_only_ok_candidate_entries() -> None:
    if not kept(DEFAULT_BUDGET):
        pytest.skip(f"{DEFAULT_BUDGET} is abandoned")
    assert not_ok(measure(DEFAULT_BUDGET, "candidate")) == []


def test_a_kept_default_budget_ends_nothing_in_sleep_in_the_strict_scenarios() -> None:
    if not kept(DEFAULT_BUDGET):
        pytest.skip(f"{DEFAULT_BUDGET} is abandoned")
    assert sleep_enders(measure(DEFAULT_BUDGET, "candidate")) == []


def test_an_abandoned_default_budget_changes_no_pinned_value() -> None:
    doc = experiment(DEFAULT_BUDGET)
    if kept(DEFAULT_BUDGET):
        pytest.skip(f"{DEFAULT_BUDGET} is kept")
    assert doc.get("pinned_changes") == [], doc.get("pinned_changes")


def test_the_default_budget_notes_name_the_default_engine(tmp_path: Path) -> None:
    default = engines_answer(tmp_path).get("default")
    assert isinstance(default, str) and default, (
        f"GET /api/meta/engines answers no default: {default!r}"
    )
    text = notes(DEFAULT_BUDGET)
    assert named(text, default), f"the notes of {DEFAULT_BUDGET} do not name `{default}`"


def test_the_default_budget_lists_every_changed_pinned_value(tmp_path: Path) -> None:
    unlisted = unlisted_changes(DEFAULT_BUDGET, tmp_path)
    assert unlisted == [], f"changed pinned values missing from pinned_changes: {unlisted}"
