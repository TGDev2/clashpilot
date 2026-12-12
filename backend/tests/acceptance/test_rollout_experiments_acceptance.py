"""Acceptance tests for T22: the `rollout-candidates` and `rollout-budget` experiments of the
heuristics (SPEC 4.6, ADR-T4).

Frozen with the task.

Guarantees:

- `docs/bench/experiments/rollout-candidates.json` (choice of the scored candidates) and
  `docs/bench/experiments/rollout-budget.json` (evaluation budget and the evaluations of the trace)
  exist, of theme `heuristics`, and `node scripts/bench.mjs experiments --check` exits 0.
- The `baseline` and `candidate` measures of each cover the ten scenarios for the engines
  `baseline` and `rollout`, with the scenario fingerprints of `docs/bench/before.json`; those of a
  kept experiment (`kept: true`) also cover every other registered engine (`cpsat` and `auto` start
  from the `rollout` plan). They are one-pass measures: `seconds.passes` holds one value per
  scenario-engine pair, four at most for a remeasured pair.
- Kept: the verdict recomputed by `compare` is `keep` (at least one better measure, none worse on
  any scenario nor any engine), every entry of its `candidate` measure has `status: "ok"`, and
  `sleep_ends` is 0 there in the strict scenarios. Abandoned: `notes` (a non-empty text) says what
  was tried and why it is abandoned, and `pinned_changes` is empty.
- The strict "no idle builder" rule still holds:
  `backend/tests/unit/test_strict_avoidable_idle_gap.py` passes without a change of its 900 s
  threshold nor of its engines.
- On a seeded instance of 60 tasks in strict mode, with `max_rollouts` at 200, at 10 then at 3,
  the plan of the `rollout` engine is accepted by `simulate` and the number of evaluations recorded
  in its trace is between 1 and `max_rollouts`.
- Kept: every pinned value that changed (the `PROGRESS_DIGESTS` digests, the `max_rollouts`
  default of `PlannerConfig`, an expected plan or a trace shape of a frozen test) is listed in its
  `pinned_changes`, with its old and new value.

Readings fixed here:

- Each experiment file follows the shape of T02 (`planbench/experiments.py`): `baseline` and
  `candidate` are file names under `docs/bench/experiments/<id>/`, each a measure file
  `{"scenarios": {id: {"engines": {engine: entry}}}, "commit": ...}`; `pinned_changes` is a list
  of strings, `notes` a string. Every guarantee about "each" experiment is one test per id.
- "the ten scenarios" and "the fingerprints of `before.json`": every scenario id of
  `docs/bench/before.json`, and for each pair the `fingerprint` of the same pair there.
- "every other registered engine": the engines of `PLANNERS` (after importing
  `clashpilot.planning`) that `before.json` also measured, so that a later change of the engine set
  does not change what these experiments had to measure (SPEC 6: no dependence on the number of
  engines).
- "one value per pair, four at most for a remeasured pair": `seconds.passes` holds between one and
  four values, in both measures, for every pair the measure holds.
- "the verdict recomputed by `compare`": `node scripts/bench.mjs compare <baseline> <candidate>
  --json` (the T02 shape, key `verdict`).
- "the strict scenarios": the scenarios whose `schedule.json` policy mode is `strict`.
- Abandoned: `notes` is a non-empty text and `pinned_changes` is `[]`; what the text says (the
  variants tried, why the experiment is abandoned) is left to the human reader.
- "passes without a change of its 900 s threshold nor of its engines": the probe module, loaded
  from its path, holds `TOLERATED_S == 900`, its test is parametrized with exactly the engines
  `baseline`, `rollout`, `auto` (in that order) and the seeds 1 and 2, and its test function,
  called for each of those six pairs, raises nothing. One test per pair, so that each stays under
  the pytest limit of 20 s.
- "a seeded instance of 60 tasks in strict mode": `generate_problem(60, seed=3, days=90,
  builders=2)` of `backend/tests/support/instances.py` with `Policy(mode="strict")` and nothing
  else replaced (seed 3: the seeds 1 and 2 are those of the probe and of the strict guards). The
  engine gets `DEFAULT_OBJECTIVE` of `clashpilot.planning.service` and `TEST_CONFIG` of
  `support/problems.py` with only `max_rollouts` replaced (200 is the value `TEST_CONFIG` holds).
  "accepted by `simulate`": `simulate(problem, plan).valid` with no violation. "the evaluations
  recorded in its trace": the candidates of every `Decision` of `plan.trace` whose score is not
  `INVALID_SCORE` (the reading of the frozen E08 test and of `test_strict_rollout_guards.py`).
- "the no idle builder rule still holds" and "accepted by `simulate`": these guarantees speak of
  the engines the experiments leave (each change kept, or removed). Each of their tests first
  judges the code as it is, so a broken engine is named by its own assertion, then requires both
  recorded experiments: it is red until both are done.
- "every pinned value that changed", for a kept experiment: the values are compared between two
  commits the experiment fixes, so later tasks cannot change this reading: `old` = the `commit` of
  its `baseline` measure (the code before its change; a copied measure keeps the commit it was
  taken on), `new` = the commit that added its experiment file (`HEAD` while git does not hold it).
  When git added the file of the other experiment of this task after `old` and no later than
  `new`, `old` is that commit instead: a `baseline` copied from the first experiment's measures
  predates the first record, and what the first experiment changed is listed in its own file (the
  protocol records an experiment before the next one starts). A value is listed when one entry of
  the experiment's own `pinned_changes` holds it. "holds its old and new value": one entry holds a
  spelling of the old value and, when the file or class gained any value of that kind, a spelling
  of one of the gained values. A number is found written as Python prints it, with `_` or `,`
  between thousands, or (a float) without its `.0`.
  - the `PROGRESS_DIGESTS` digests: in each Python file of `backend/tests` that exists at `old`
    and that git shows modified or deleted at `new`, the string constants, docstrings aside, that
    are a sha256 digest (64 lower-case hexadecimal characters). A digest of `old` gone at `new` is
    an old value.
  - the `max_rollouts` default of `PlannerConfig`, and any other default of it (the strict guards
    pin them all): the defaults of the dataclass `PlannerConfig` of
    `backend/src/clashpilot/planning/registry.py`, read with `ast` from git at `old` and `new`. A
    field whose default differs, or that is gone, is named in one entry that also holds its old
    value (and its new value when the field still exists).
  - an expected plan or a trace shape of a frozen test: in each Python file of
    `backend/tests/acceptance`, and in the two strict probes of the task
    (`tests/unit/test_strict_rollout_guards.py`, `tests/unit/test_strict_avoidable_idle_gap.py`),
    that exists at `old` and that git shows modified or deleted at `new`, the literal constants
    (numbers and texts; booleans, `None` and docstrings aside), counted with their repeats. Each
    literal whose count dropped is an old value; the literals whose count grew are the new values.
    An expected plan written otherwise than with literals is only checked by the human reader (see
    the task report).

Every helper that decides something is first checked on what the repository already holds: the
recorded experiments `base-policy` (abandoned) and `solver-bound` (kept) and `before.json` for the
experiment and measure readers, `home-small-strict` for the strict reading, the probe file as it is
for the probe reader, the plans of the present `rollout` engine on the seeded instance for the
plan reader (which refuses them once broken by hand: a moved end, a smaller budget, an empty
trace), the history of the repository for the git readers (the commit that recorded
`solver-bound`, which lies in the window of `base-policy`, whose baseline is a copy of the
`solver-bound` candidate; the commit that changed the `STRATEGIES_SHA256` digest of
`tests/unit/test_strict_rollout_guards.py`; the commit that dropped the literal `70` of
`tests/acceptance/test_simulator_acceptance.py`) and an empty experiments folder for the command
runner.
"""

from __future__ import annotations

import ast
import dataclasses
import importlib.util
import json
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
TESTS_DIR = ROOT / "backend" / "tests"
BENCH = ROOT / "scripts" / "bench.mjs"
SCENARIOS = ROOT / "backend" / "planbench" / "scenarios"
BEFORE = ROOT / "docs" / "bench" / "before.json"
EXPERIMENTS = ROOT / "docs" / "bench" / "experiments"
EXPERIMENT_IDS = ("rollout-candidates", "rollout-budget")
REGISTRY = "backend/src/clashpilot/planning/registry.py"
TESTS = "backend/tests"
FROZEN_DIR = "backend/tests/acceptance/"
STRICT_PROBES = (
    "backend/tests/unit/test_strict_rollout_guards.py",
    "backend/tests/unit/test_strict_avoidable_idle_gap.py",
)
IDLE_PROBE = TESTS_DIR / "unit" / "test_strict_avoidable_idle_gap.py"
PROBE_FUNCTION = "test_no_builder_waits_while_a_task_could_start"
PROBE_ENGINES = ["baseline", "rollout", "auto"]
PROBE_SEEDS = [1, 2]
PROBE_THRESHOLD_S = 900

# Witnesses read in the repository: an abandoned and a kept experiment of earlier tasks, the
# commit that recorded the kept one, the commit that changed the STRATEGIES_SHA256 digest of the
# strict rollout guards, and the commit that dropped a number of the frozen simulator test.
ABANDONED = "base-policy"
KEPT = "solver-bound"
RECORDED_BOUND = "aa6e14aafdad6ae0e4e22a6c449892c2ad21f8e4"
GUARDS = "backend/tests/unit/test_strict_rollout_guards.py"
DIGEST_CHANGED = "71b35d9283891e8715ad43fcf4a41fabb948870a"
OLD_STRATEGIES = "503be85f5b2b6b0d06fcdefbe14e533014ff0d6acda2d43bcad386c1faa72cc9"
NEW_STRATEGIES = "930b9256fa2946caec8b35b28ee5df3f793a99d7b737eed6fc0ac2c5af87541c"
SIMULATOR_TEST = "backend/tests/acceptance/test_simulator_acceptance.py"
LITERAL_DROPPED = "664d8a76e7c4ae0306e9b964faebface4c797b12"
DROPPED_NUMBER = 70

BASE_ENGINES = ("baseline", "rollout")
SCENARIO = "home-small-strict"
SEED = 3
BUDGETS = (200, 10, 3)
DIGEST = re.compile(r"[0-9a-f]{64}")


# --------------------------------------------------------------------------- command line


def bench(*arguments: str | Path) -> subprocess.CompletedProcess[str]:
    assert BENCH.is_file(), "scripts/bench.mjs is missing"
    return subprocess.run(
        ["node", str(BENCH), *(str(argument) for argument in arguments)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=19,
        check=False,
    )


def described(result: subprocess.CompletedProcess[str]) -> str:
    return f"exit {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"


def git(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.quotepath=off", *arguments],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=19,
        check=False,
    )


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


def experiment(experiment_id: str) -> dict[str, Any]:
    path = EXPERIMENTS / f"{experiment_id}.json"
    assert path.is_file(), (
        f"{experiment_file(experiment_id)} is missing: "
        f"the {experiment_id} experiment has not been recorded"
    )
    doc = read_json(path)
    assert isinstance(doc, dict), f"the {experiment_id} experiment file must hold one JSON object"
    return doc


def recorded() -> None:
    """Both experiments of the task are recorded."""
    for experiment_id in EXPERIMENT_IDS:
        experiment(experiment_id)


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


def uncovered(data: dict[str, Any], engines: tuple[str, ...] | list[str]) -> list[str]:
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


def required_engines(experiment_id: str) -> list[str]:
    """`baseline` and `rollout`, plus, for a kept experiment, the registered engines before.json
    has."""
    engines = list(BASE_ENGINES)
    if kept(experiment_id):
        measured = {engine for _, engine, _ in pairs(before())}
        engines += [e for e in registered_engines() if e in measured and e not in engines]
    return engines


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


def window(experiment_id: str) -> tuple[str, str, list[str]]:
    """The two commits of a kept experiment and the entries that list its changed values."""
    new = added_commit(experiment_file(experiment_id)) or "HEAD"
    records = [
        added_commit(experiment_file(other)) for other in EXPERIMENT_IDS if other != experiment_id
    ]
    old = window_start(measure_commit(experiment_id, "baseline"), records, new)
    return old, new, pinned_entries(experiment_id)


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


def config_defaults(commit: str) -> dict[str, Any]:
    """The field defaults of `PlannerConfig` in `registry.py` at `commit`, read with `ast`."""
    source = git_show(commit, REGISTRY)
    assert source is not None, f"git cannot show {REGISTRY} at commit {commit}"
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef) and node.name == "PlannerConfig":
            return {
                item.target.id: ast.literal_eval(item.value)
                for item in node.body
                if isinstance(item, ast.AnnAssign)
                and isinstance(item.target, ast.Name)
                and item.value is not None
            }
    raise AssertionError(f"no PlannerConfig in {REGISTRY} at commit {commit}")


def unlisted_defaults(old: dict[str, Any], new: dict[str, Any], entries: list[str]) -> list[str]:
    """The `PlannerConfig` defaults changed or gone that no entry names with their values."""
    unlisted = []
    for field, value in old.items():
        if field in new and new[field] == value:
            continue
        needles = [[field], spellings(value)]
        if field in new:
            needles.append(spellings(new[field]))
        if not lists(entries, *needles):
            unlisted.append(f"{field}: {value!r} -> {new.get(field, 'removed')!r}")
    return unlisted


# --------------------------------------------------------------------------- test modules


def put_tests_on_path() -> None:
    """`backend/tests` on the import path, so that `support` and the probe module load."""
    if str(TESTS_DIR) not in sys.path:
        sys.path.insert(0, str(TESTS_DIR))


def load(path: Path, name: str) -> ModuleType:
    """A test module loaded from its path under its own name."""
    if name in sys.modules:
        return sys.modules[name]
    put_tests_on_path()
    assert path.is_file(), f"{path} is missing"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None, f"{path} cannot be loaded"
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def idle_probe() -> ModuleType:
    return load(IDLE_PROBE, "t22_acceptance_idle_probe")


def parameters(function: Any) -> dict[str, list[Any]]:
    """The `pytest.mark.parametrize` arguments of a test function: name -> values."""
    found: dict[str, list[Any]] = {}
    for mark in getattr(function, "pytestmark", []):
        if mark.name == "parametrize":
            found[mark.args[0]] = list(mark.args[1])
    return found


def probe_reading() -> tuple[Any, Any, dict[str, list[Any]]]:
    """The probe's threshold, test function and parameters."""
    probe = idle_probe()
    function = getattr(probe, PROBE_FUNCTION, None)
    assert function is not None, f"{IDLE_PROBE.name} lost {PROBE_FUNCTION}"
    return getattr(probe, "TOLERATED_S", None), function, parameters(function)


# --------------------------------------------------------------------------- the seeded instance


def seeded_problem() -> Any:
    put_tests_on_path()
    from clashpilot.planning.model import Policy
    from support.instances import generate_problem

    problem = generate_problem(60, seed=SEED, days=90, builders=2)
    return dataclasses.replace(problem, policy=Policy(mode="strict"))


def budget_config(budget: int) -> Any:
    put_tests_on_path()
    from support.problems import TEST_CONFIG

    return dataclasses.replace(TEST_CONFIG, max_rollouts=budget)


def rollout_plan(budget: int) -> Any:
    from clashpilot.planning.registry import PLANNERS
    from clashpilot.planning.service import DEFAULT_OBJECTIVE

    registered_engines()
    return PLANNERS["rollout"].solve(seeded_problem(), DEFAULT_OBJECTIVE, budget_config(budget))


def evaluations(plan: Any) -> int:
    """The scored candidates recorded in the trace."""
    from clashpilot.planning.model import INVALID_SCORE

    return sum(1 for d in plan.trace for c in d.candidates if c.score != INVALID_SCORE)


def plan_faults(problem: Any, plan: Any, max_rollouts: int) -> list[str]:
    """What makes a plan of the seeded instance fail the guarantee; empty when it holds."""
    from clashpilot.planning.simulate import simulate

    faults = []
    result = simulate(problem, plan)
    if not result.valid or result.violations:
        faults.append(f"simulate refuses the plan: {[v.code for v in result.violations]}")
    count = evaluations(plan)
    if not 1 <= count <= max_rollouts:
        faults.append(f"the trace records {count} evaluations, outside 1..{max_rollouts}")
    return faults


@pytest.fixture(scope="module")
def seeded_plans() -> dict[int, Any]:
    """The `rollout` plan of the seeded instance for each budget, computed once."""
    return {budget: rollout_plan(budget) for budget in BUDGETS}


# --------------------------------------------------------------------------- helper witnesses


def test_the_measure_readers_read_before_json() -> None:
    reference = before()
    assert len(reference["scenarios"]) == 10
    assert uncovered(reference, list(BASE_ENGINES)) == []
    counts = pass_counts(reference)
    assert counts[(SCENARIO, "rollout")] == 3


def test_the_experiment_readers_read_the_recorded_experiments() -> None:
    assert experiment(ABANDONED)["theme"] == "heuristics"
    assert kept(ABANDONED) is False
    assert kept(KEPT) is True
    assert required_engines(ABANDONED) == list(BASE_ENGINES)
    assert set(required_engines(KEPT)) == {"baseline", "rollout", "cpsat", "auto"}
    for role in ("baseline", "candidate"):
        assert uncovered(measure(ABANDONED, role), list(BASE_ENGINES)) == []
        assert uncovered(measure(KEPT, role), required_engines(KEPT)) == []
        assert outside_passes(measure(ABANDONED, role)) == {}
    assert len(uncovered(measure(ABANDONED, "candidate"), required_engines(KEPT))) == 20
    assert pinned_entries(ABANDONED) == []
    assert pinned_entries(KEPT) == []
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


def test_the_probe_reader_reads_the_idle_probe() -> None:
    threshold, function, found = probe_reading()
    assert callable(function)
    assert threshold == PROBE_THRESHOLD_S
    assert found == {"engine": PROBE_ENGINES, "seed": PROBE_SEEDS}


def test_the_git_readers_read_the_history() -> None:
    assert added_commit(experiment_file(KEPT)) == RECORDED_BOUND
    assert added_commit(experiment_file("never-recorded")) is None
    before_it = f"{DIGEST_CHANGED}~1"
    assert GUARDS in changed_tests(before_it, DIGEST_CHANGED)
    assert changed_tests(RECORDED_BOUND, RECORDED_BOUND) == []
    assert frozen(GUARDS) and frozen(SIMULATOR_TEST)
    assert not frozen("backend/tests/unit/test_planning_rollout.py")
    old = digest_texts(git_show(before_it, GUARDS))
    new = digest_texts(git_show(DIGEST_CHANGED, GUARDS))
    assert OLD_STRATEGIES in old and OLD_STRATEGIES not in new
    assert NEW_STRATEGIES in new
    assert unlisted_digests(old, new, []) == [OLD_STRATEGIES]
    listed = [f"STRATEGIES_SHA256: {OLD_STRATEGIES} -> {NEW_STRATEGIES}"]
    assert unlisted_digests(old, new, listed) == []
    assert digest_texts(git_show(RECORDED_BOUND, "backend/tests/never_written.py")) == set()


def test_the_window_reader_finds_a_record_inside_a_copied_baseline_window() -> None:
    old = measure_commit(ABANDONED, "baseline")
    assert old == measure_commit(KEPT, "candidate")
    new = added_commit(experiment_file(ABANDONED))
    assert new is not None
    assert inside(RECORDED_BOUND, old, new)
    assert not inside(RECORDED_BOUND, RECORDED_BOUND, new)
    assert not inside(new, measure_commit(KEPT, "baseline"), RECORDED_BOUND)
    assert window_start(old, [RECORDED_BOUND], new) == RECORDED_BOUND
    assert window_start(old, [None, RECORDED_BOUND], "HEAD") == RECORDED_BOUND
    assert window_start(old, [None], new) == old
    assert window_start(RECORDED_BOUND, [RECORDED_BOUND], new) == RECORDED_BOUND
    first = measure_commit(KEPT, "baseline")
    assert window_start(first, [new], RECORDED_BOUND) == first


def test_the_planner_config_reader_reads_a_commit() -> None:
    old = config_defaults(RECORDED_BOUND)
    assert old["max_rollouts"] == 2000
    assert "solver_max_deterministic_time" in old
    assert unlisted_defaults(old, dict(old), []) == []
    smaller = {**old, "max_rollouts": 500}
    assert unlisted_defaults(old, smaller, []) == ["max_rollouts: 2000 -> 500"]
    assert unlisted_defaults(old, smaller, ["max_rollouts: 2000 -> 400"]) != []
    assert unlisted_defaults(old, smaller, ["max_rollouts 2_000 -> 500"]) == []
    gone = {key: value for key, value in old.items() if key != "max_rollouts"}
    assert unlisted_defaults(old, gone, ["max_rollouts 2000 removed"]) == []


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
    source = (
        'def check():\n    """20 in a docstring."""\n    return [{plan}, ("t1", 1), True, None]\n'
    )
    old = literal_counts(source.format(plan='("t2", 7200), ("t3", 2000)'))
    new = literal_counts(source.format(plan='("t2", 7200), ("t4", 2000)'))
    assert old[("int", 20)] == 0 and old[("str", "t1")] == 1 and old[("int", 2000)] == 1
    assert unlisted_literals(old, new, []) == ["t3"]
    assert unlisted_literals(old, new, ["expected plan: t3 dropped"]) == ["t3"]
    assert unlisted_literals(old, new, ["expected plan: t3 -> t4"]) == []
    longer = literal_counts(source.format(plan='("t2", 7200), ("t3", 2000), ("t3", 2000)'))
    assert unlisted_literals(longer, old, []) == [2000, "t3"]
    assert unlisted_literals(longer, old, ["second t3 of 2_000 s removed"]) == []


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
    assert unlisted_digests(old, set(), [f"{first} removed"]) == []


def test_the_mention_reader_finds_a_field_with_its_values() -> None:
    entries = ["max_rollouts: 2000 -> 500", "other"]
    assert lists(entries, ["max_rollouts"], spellings(2000), spellings(500))
    assert lists(["max_rollouts: 2,000 -> 1_000"], spellings(2000), spellings(1000))
    assert lists(["x 20 -> 40"], ["x"], spellings(20.0), spellings(40.0))
    assert not lists(entries, ["max_rollouts"], spellings(1000))


def test_the_check_command_runs_on_an_empty_folder(tmp_path: Path) -> None:
    result = bench("experiments", "--check", "--dir", tmp_path)
    assert result.returncode == 0, described(result)


def test_the_plan_reader_refuses_a_broken_plan(seeded_plans: dict[int, Any]) -> None:
    """Each reading the plan test asserts answers otherwise on a plan broken by hand."""
    problem = seeded_problem()
    plan = seeded_plans[BUDGETS[0]]
    assert plan_faults(problem, plan, BUDGETS[0]) == []
    first = plan.assignments[0]
    moved = dataclasses.replace(first, end=first.end + 60)
    broken = dataclasses.replace(plan, assignments=(moved, *plan.assignments[1:]))
    assert len(plan_faults(problem, broken, BUDGETS[0])) == 1
    assert evaluations(plan) >= 1
    assert len(plan_faults(problem, plan, evaluations(plan) - 1)) == 1
    untraced = dataclasses.replace(plan, trace=())
    assert len(plan_faults(problem, untraced, BUDGETS[0])) == 1


# --------------------------------------------------------------------------- the experiment files


@pytest.mark.parametrize("experiment_id", EXPERIMENT_IDS)
def test_the_experiment_file_exists_with_theme_heuristics(experiment_id: str) -> None:
    doc = experiment(experiment_id)
    assert doc.get("id") == experiment_id, doc.get("id")
    assert doc.get("theme") == "heuristics", doc.get("theme")


def test_the_experiments_check_exits_0() -> None:
    recorded()
    result = bench("experiments", "--check")
    assert result.returncode == 0, described(result)


@pytest.mark.parametrize("role", ["baseline", "candidate"])
@pytest.mark.parametrize("experiment_id", EXPERIMENT_IDS)
def test_each_measure_covers_the_ten_scenarios_for_baseline_and_rollout(
    experiment_id: str, role: str
) -> None:
    assert uncovered(measure(experiment_id, role), list(BASE_ENGINES)) == []


@pytest.mark.parametrize("role", ["baseline", "candidate"])
@pytest.mark.parametrize("experiment_id", EXPERIMENT_IDS)
def test_a_kept_experiment_covers_every_registered_engine(experiment_id: str, role: str) -> None:
    if not kept(experiment_id):
        pytest.skip(f"{experiment_id} is abandoned: baseline and rollout are enough")
    assert uncovered(measure(experiment_id, role), required_engines(experiment_id)) == []


@pytest.mark.parametrize("role", ["baseline", "candidate"])
@pytest.mark.parametrize("experiment_id", EXPERIMENT_IDS)
def test_each_measure_is_a_one_pass_measure(experiment_id: str, role: str) -> None:
    data = measure(experiment_id, role)
    assert pass_counts(data), f"the `{role}` measure of {experiment_id} holds no pair"
    wrong = outside_passes(data)
    assert wrong == {}, f"`seconds.passes` must hold one to four values: {wrong}"


# --------------------------------------------------------------------------- kept or abandoned


@pytest.mark.parametrize("experiment_id", EXPERIMENT_IDS)
def test_a_kept_experiment_has_a_keep_verdict_recomputed_by_compare(experiment_id: str) -> None:
    if not kept(experiment_id):
        pytest.skip(f"{experiment_id} is abandoned")
    assert verdict(experiment_id) == "keep"


@pytest.mark.parametrize("experiment_id", EXPERIMENT_IDS)
def test_a_kept_experiment_has_only_ok_candidate_entries(experiment_id: str) -> None:
    if not kept(experiment_id):
        pytest.skip(f"{experiment_id} is abandoned")
    assert not_ok(measure(experiment_id, "candidate")) == []


@pytest.mark.parametrize("experiment_id", EXPERIMENT_IDS)
def test_a_kept_experiment_ends_nothing_in_sleep_in_the_strict_scenarios(
    experiment_id: str,
) -> None:
    if not kept(experiment_id):
        pytest.skip(f"{experiment_id} is abandoned")
    assert sleep_enders(measure(experiment_id, "candidate")) == []


@pytest.mark.parametrize("experiment_id", EXPERIMENT_IDS)
def test_an_abandoned_experiment_says_why_and_changes_no_pinned_value(experiment_id: str) -> None:
    doc = experiment(experiment_id)
    if kept(experiment_id):
        pytest.skip(f"{experiment_id} is kept")
    notes = doc.get("notes")
    assert isinstance(notes, str) and notes.strip(), "`notes` must say what was tried"
    assert doc.get("pinned_changes") == [], doc.get("pinned_changes")


# --------------------------------------------------------------------------- pinned values


@pytest.mark.parametrize("experiment_id", EXPERIMENT_IDS)
def test_a_kept_experiment_lists_every_changed_digest_of_an_existing_test(
    experiment_id: str,
) -> None:
    if not kept(experiment_id):
        pytest.skip(f"{experiment_id} is abandoned")
    old, new, entries = window(experiment_id)
    unlisted = {}
    for path in changed_tests(old, new):
        texts = unlisted_digests(
            digest_texts(git_show(old, path)), digest_texts(git_show(new, path)), entries
        )
        if texts:
            unlisted[path] = texts
    assert unlisted == {}, f"changed pinned digests missing from pinned_changes: {unlisted}"


@pytest.mark.parametrize("experiment_id", EXPERIMENT_IDS)
def test_a_kept_experiment_lists_every_changed_planner_config_default(experiment_id: str) -> None:
    if not kept(experiment_id):
        pytest.skip(f"{experiment_id} is abandoned")
    old, new, entries = window(experiment_id)
    unlisted = unlisted_defaults(config_defaults(old), config_defaults(new), entries)
    assert unlisted == [], f"changed PlannerConfig defaults missing from pinned_changes: {unlisted}"


@pytest.mark.parametrize("experiment_id", EXPERIMENT_IDS)
def test_a_kept_experiment_lists_every_changed_literal_of_a_frozen_test(
    experiment_id: str,
) -> None:
    if not kept(experiment_id):
        pytest.skip(f"{experiment_id} is abandoned")
    old, new, entries = window(experiment_id)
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


# --------------------------------------------------------------------------- engines left behind


@pytest.mark.parametrize("seed", PROBE_SEEDS)
@pytest.mark.parametrize("engine", PROBE_ENGINES)
def test_the_idle_probe_passes_with_its_threshold_and_engines(engine: str, seed: int) -> None:
    threshold, function, found = probe_reading()
    assert threshold == PROBE_THRESHOLD_S, f"the idle probe threshold moved to {threshold}"
    assert found == {"engine": PROBE_ENGINES, "seed": PROBE_SEEDS}, found
    function(engine=engine, seed=seed)
    recorded()


@pytest.mark.parametrize("budget", BUDGETS)
def test_the_seeded_strict_rollout_plan_is_valid_within_its_budget(
    budget: int, seeded_plans: dict[int, Any]
) -> None:
    plan = seeded_plans[budget]
    assert plan.assignments, "the seeded plan holds no assignment"
    assert plan_faults(seeded_problem(), plan, budget) == []
    recorded()
