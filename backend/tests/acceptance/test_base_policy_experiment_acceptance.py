"""Acceptance tests for T14: the `base-policy` experiment of the heuristics (SPEC 4.6, ADR-T4).

Frozen with the task.

Guarantees:

- `docs/bench/experiments/base-policy.json` exists (priority rule of the base policy), of theme
  `heuristics`, and `node scripts/bench.mjs experiments --check` exits 0.
- Its `baseline` and `candidate` measures cover the ten scenarios for the engines `baseline` and
  `rollout`, with the scenario fingerprints of `docs/bench/before.json`; when the experiment is
  kept (`kept: true`) they also cover every other registered engine (`cpsat` and `auto` start from
  the `rollout` plan). They are one-pass measures: `seconds.passes` holds one value per
  scenario-engine pair, four at most for a remeasured pair.
- Kept: the verdict recomputed by `compare` is `keep`, every entry of its `candidate` measure has
  `status: "ok"`, and `sleep_ends` is 0 there in the strict scenarios. Abandoned: `notes` (a
  non-empty text) says what was tried and why it is abandoned, and `pinned_changes` is empty.
- The strict "no idle builder" rule still holds:
  `backend/tests/unit/test_strict_avoidable_idle_gap.py` passes without a change of its 900 s
  threshold nor of its engines.
- On a seeded instance of 60 tasks in strict mode, the plan of the `baseline` engine and the one
  of the `rollout` engine are accepted by `simulate`, without the warning `heuristic_invalid_plan`,
  and the number of evaluations recorded in the `rollout` trace does not exceed
  `PlannerConfig.max_rollouts`.
- Kept: every pinned value that changed (the `PROGRESS_DIGESTS` digests, the expected plan of a
  frozen test) is listed in `pinned_changes`, with its old and new value.

Readings fixed here:

- The experiment file follows the shape of T02 (`planbench/experiments.py`): `baseline` and
  `candidate` are file names under `docs/bench/experiments/base-policy/`, each a measure file
  `{"scenarios": {id: {"engines": {engine: entry}}}, "commit": ...}`; `pinned_changes` is a list
  of strings, `notes` a string.
- "the ten scenarios" and "the fingerprints of `before.json`": every scenario id of
  `docs/bench/before.json`, and for each pair the `fingerprint` of the same pair there.
- "every other registered engine": the engines of `PLANNERS` (after importing
  `clashpilot.planning`) that `before.json` also measured, so that a later change of the engine set
  does not change what this experiment had to measure (SPEC 6: no dependence on the number of
  engines).
- "one value per pair, four at most for a remeasured pair": `seconds.passes` holds between one and
  four values, in both measures, for every pair the measure holds.
- "the verdict recomputed by `compare`": `node scripts/bench.mjs compare <baseline> <candidate>
  --json` (the T02 shape, key `verdict`).
- "the strict scenarios": the scenarios whose `schedule.json` policy mode is `strict`.
- Abandoned: `notes` is a non-empty text and `pinned_changes` is `[]`; what the text says (the
  rules tried, why the experiment is abandoned) is left to the human reader.
- "passes without a change of its 900 s threshold nor of its engines": the probe module, loaded
  from its path, holds `TOLERATED_S == 900`, its test is parametrized with exactly the engines
  `baseline`, `rollout`, `auto` (in that order) and the seeds 1 and 2, and its test function,
  called for each of those six pairs, raises nothing. One test per pair, so that each stays under
  the pytest limit of 20 s.
- "a seeded instance of 60 tasks in strict mode": `generate_problem(60, seed=3, days=90,
  builders=2)` of `backend/tests/support/instances.py` with `Policy(mode="strict")` and nothing
  else replaced (seed 3: the seeds 1 and 2 are the probe's). The engines get `DEFAULT_OBJECTIVE`
  of `clashpilot.planning.service` and `TEST_CONFIG` of `support/problems.py` (its
  `max_rollouts` is the `PlannerConfig.max_rollouts` the plan is held to). "accepted by
  `simulate`": `simulate(problem, plan).valid` with no violation. "the evaluations recorded in the
  trace": the candidates of every `Decision` of `plan.trace` whose score is not `INVALID_SCORE`
  (the reading of `test_strict_rollout_guards.py`).
- "the no idle builder rule still holds" and "accepted by `simulate`": these guarantees speak of
  the engines the experiment leaves (the change kept, or removed). Each of their tests first judges
  the code as it is, so a broken engine is named by its own assertion, then requires the recorded
  experiment: it is red until the experiment is done.
- "every pinned value that changed, the `PROGRESS_DIGESTS` digests": in each Python file of
  `backend/tests` that exists at the `commit` of the `baseline` measure (the code before the
  change) and that git shows modified or deleted at the commit that added the experiment file
  (`HEAD` while git does not hold that file yet), the string constants, docstrings aside, that are
  a sha256 digest (64 lower-case hexadecimal characters): `PROGRESS_DIGESTS` of
  `test_strict_rollout_guards.py` among them. A digest of the first commit that is gone at the
  second is an old value: one entry of `pinned_changes` must hold it as written, together with one
  of the digests the file gained (its new value) when it gained any. Both commits are fixed by the
  experiment, so later tasks cannot change this reading. An expected plan written otherwise than
  as a digest is only checked by the human reader (see the task report).

Every helper that decides something is first checked on what the repository already holds:
`before.json` for the measure readers, `home-small-strict` for the strict reading, the probe file
as it is for the probe reader, the plans of the present engines on the seeded instance for the plan
reader (which refuses them once broken by hand: a moved end, an added warning, a smaller budget),
the history of the repository for the git readers (the commit that recorded `solver-bound`, and the
commit that changed the `STRATEGIES_SHA256` digest of `tests/unit/test_strict_rollout_guards.py`)
and an empty experiments folder for the command runner.
"""

from __future__ import annotations

import ast
import dataclasses
import importlib.util
import json
import re
import subprocess
import sys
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
EXPERIMENT_ID = "base-policy"
EXPERIMENT = EXPERIMENTS / f"{EXPERIMENT_ID}.json"
EXPERIMENT_FILE = f"docs/bench/experiments/{EXPERIMENT_ID}.json"
TESTS = "backend/tests"
IDLE_PROBE = TESTS_DIR / "unit" / "test_strict_avoidable_idle_gap.py"
PROBE_FUNCTION = "test_no_builder_waits_while_a_task_could_start"
PROBE_ENGINES = ["baseline", "rollout", "auto"]
PROBE_SEEDS = [1, 2]
PROBE_THRESHOLD_S = 900

# Witnesses read in the history: the commit that recorded the solver-bound experiment, and the
# commit that changed the STRATEGIES_SHA256 digest of the strict rollout guards.
RECORDED_BOUND = "aa6e14aafdad6ae0e4e22a6c449892c2ad21f8e4"
GUARDS = "backend/tests/unit/test_strict_rollout_guards.py"
DIGEST_CHANGED = "71b35d9283891e8715ad43fcf4a41fabb948870a"
OLD_STRATEGIES = "503be85f5b2b6b0d06fcdefbe14e533014ff0d6acda2d43bcad386c1faa72cc9"
NEW_STRATEGIES = "930b9256fa2946caec8b35b28ee5df3f793a99d7b737eed6fc0ac2c5af87541c"

BASE_ENGINES = ("baseline", "rollout")
SCENARIO = "home-small-strict"
SEED = 3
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


# --------------------------------------------------------------------------- measure files


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def before() -> dict[str, Any]:
    data: dict[str, Any] = read_json(BEFORE)
    return data


def experiment() -> dict[str, Any]:
    assert EXPERIMENT.is_file(), (
        f"{EXPERIMENT.relative_to(ROOT).as_posix()} is missing: "
        "the base-policy experiment has not been recorded"
    )
    doc = read_json(EXPERIMENT)
    assert isinstance(doc, dict), "the base-policy experiment file must hold one JSON object"
    return doc


def measure_path(role: str) -> Path:
    name = experiment().get(role)
    assert isinstance(name, str) and name, f"the base-policy experiment names no `{role}` file"
    path = EXPERIMENTS / EXPERIMENT_ID / name
    assert path.is_file(), f"the `{role}` measure {path.relative_to(ROOT).as_posix()} is missing"
    return path


def measure(role: str) -> dict[str, Any]:
    data = read_json(measure_path(role))
    assert isinstance(data, dict) and isinstance(data.get("scenarios"), dict), (
        f"the `{role}` measure of base-policy is not a measure file"
    )
    return data


def kept() -> bool:
    value = experiment().get("kept")
    assert isinstance(value, bool), "`kept` of the base-policy experiment must be a boolean"
    return value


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


def registered_engines() -> list[str]:
    import clashpilot.planning  # noqa: F401  (registers the engines)
    from clashpilot.planning.registry import PLANNERS

    return sorted(PLANNERS)


def required_engines() -> list[str]:
    """`baseline` and `rollout`, plus, for a kept experiment, the registered engines before.json
    has."""
    engines = list(BASE_ENGINES)
    if kept():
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


def compared(first: Path, second: Path) -> dict[str, Any]:
    result = bench("compare", first, second, "--json")
    assert result.returncode == 0, described(result)
    data: dict[str, Any] = json.loads(result.stdout)
    return data


def measure_commit(role: str) -> str:
    commit = measure(role).get("commit")
    assert isinstance(commit, str) and commit, f"the `{role}` measure records no commit"
    return commit


# --------------------------------------------------------------------------- pinned digests


def lists(entries: list[str], *needles: list[str]) -> bool:
    """One entry holds, for each group of spellings, at least one of them."""
    return any(all(any(text in entry for text in group) for group in needles) for entry in entries)


def digest_texts(source: str | None) -> set[str]:
    """The string constants of a test source that are a sha256 digest, docstrings aside."""
    if source is None:
        return set()
    tree = ast.parse(source)
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, owners) and node.body and isinstance(node.body[0], ast.Expr)
    }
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
    return load(IDLE_PROBE, "t14_acceptance_idle_probe")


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


def config() -> Any:
    put_tests_on_path()
    from support.problems import TEST_CONFIG

    return TEST_CONFIG


def solved(engine: str) -> Any:
    from clashpilot.planning.registry import PLANNERS
    from clashpilot.planning.service import DEFAULT_OBJECTIVE

    registered_engines()
    return PLANNERS[engine].solve(seeded_problem(), DEFAULT_OBJECTIVE, config())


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
    if "heuristic_invalid_plan" in plan.warnings:
        faults.append("the plan carries the warning heuristic_invalid_plan")
    count = evaluations(plan)
    if count > max_rollouts:
        faults.append(f"the trace records {count} evaluations, more than {max_rollouts}")
    return faults


@pytest.fixture(scope="module")
def seeded_plans() -> dict[str, Any]:
    """The plan of each base engine on the seeded instance, computed once."""
    return {engine: solved(engine) for engine in BASE_ENGINES}


# --------------------------------------------------------------------------- helper witnesses


def test_the_measure_readers_read_before_json() -> None:
    reference = before()
    assert len(reference["scenarios"]) == 10
    assert uncovered(reference, list(BASE_ENGINES)) == []
    counts = pass_counts(reference)
    assert counts[(SCENARIO, "rollout")] == 3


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
    assert added_commit("docs/bench/experiments/solver-bound.json") == RECORDED_BOUND
    assert added_commit("docs/bench/experiments/never-recorded.json") is None
    before_it = f"{DIGEST_CHANGED}~1"
    assert GUARDS in changed_tests(before_it, DIGEST_CHANGED)
    assert changed_tests(RECORDED_BOUND, RECORDED_BOUND) == []
    old = digest_texts(git_show(before_it, GUARDS))
    new = digest_texts(git_show(DIGEST_CHANGED, GUARDS))
    assert OLD_STRATEGIES in old and OLD_STRATEGIES not in new
    assert NEW_STRATEGIES in new
    assert unlisted_digests(old, new, []) == [OLD_STRATEGIES]
    listed = [f"STRATEGIES_SHA256: {OLD_STRATEGIES} -> {NEW_STRATEGIES}"]
    assert unlisted_digests(old, new, listed) == []
    assert digest_texts(git_show(RECORDED_BOUND, "backend/tests/never_written.py")) == set()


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


def test_the_check_command_runs_on_an_empty_folder(tmp_path: Path) -> None:
    result = bench("experiments", "--check", "--dir", tmp_path)
    assert result.returncode == 0, described(result)


def test_the_plan_reader_refuses_a_broken_plan(seeded_plans: dict[str, Any]) -> None:
    """Each reading the plan test asserts answers otherwise on a plan broken by hand."""
    problem = seeded_problem()
    plan = seeded_plans["rollout"]
    limit = config().max_rollouts
    assert plan_faults(problem, plan, limit) == []
    first = plan.assignments[0]
    moved = dataclasses.replace(first, end=first.end + 60)
    broken = dataclasses.replace(plan, assignments=(moved, *plan.assignments[1:]))
    assert len(plan_faults(problem, broken, limit)) == 1
    warned = dataclasses.replace(plan, warnings=(*plan.warnings, "heuristic_invalid_plan"))
    assert len(plan_faults(problem, warned, limit)) == 1
    assert evaluations(plan) >= 1
    assert len(plan_faults(problem, plan, evaluations(plan) - 1)) == 1


# --------------------------------------------------------------------------- the experiment file


def test_the_experiment_file_exists_with_theme_heuristics() -> None:
    doc = experiment()
    assert doc.get("id") == EXPERIMENT_ID, doc.get("id")
    assert doc.get("theme") == "heuristics", doc.get("theme")


def test_the_experiments_check_exits_0() -> None:
    experiment()
    result = bench("experiments", "--check")
    assert result.returncode == 0, described(result)


@pytest.mark.parametrize("role", ["baseline", "candidate"])
def test_each_measure_covers_the_ten_scenarios_for_baseline_and_rollout(role: str) -> None:
    assert uncovered(measure(role), list(BASE_ENGINES)) == []


@pytest.mark.parametrize("role", ["baseline", "candidate"])
def test_a_kept_experiment_covers_every_registered_engine(role: str) -> None:
    if not kept():
        pytest.skip("base-policy is abandoned: baseline and rollout are enough")
    assert uncovered(measure(role), required_engines()) == []


@pytest.mark.parametrize("role", ["baseline", "candidate"])
def test_each_measure_is_a_one_pass_measure(role: str) -> None:
    counts = pass_counts(measure(role))
    assert counts, f"the `{role}` measure of base-policy holds no pair"
    wrong = {f"{s} {e}": n for (s, e), n in counts.items() if not 1 <= n <= 4}
    assert wrong == {}, f"`seconds.passes` must hold one to four values: {wrong}"


# --------------------------------------------------------------------------- kept or abandoned


def test_a_kept_experiment_has_a_keep_verdict_recomputed_by_compare() -> None:
    if not kept():
        pytest.skip("base-policy is abandoned")
    result = compared(measure_path("baseline"), measure_path("candidate"))
    assert result["verdict"] == "keep", result


def test_a_kept_experiment_has_only_ok_candidate_entries() -> None:
    if not kept():
        pytest.skip("base-policy is abandoned")
    wrong = [f"{s} {e}" for s, e, entry in pairs(measure("candidate")) if entry["status"] != "ok"]
    assert wrong == []


def test_a_kept_experiment_ends_nothing_in_sleep_in_the_strict_scenarios() -> None:
    if not kept():
        pytest.skip("base-policy is abandoned")
    strict = strict_scenarios()
    wrong = [
        f"{s} {e}: {entry['quality']['sleep_ends']}"
        for s, e, entry in pairs(measure("candidate"))
        if s in strict and entry["quality"]["sleep_ends"] != 0
    ]
    assert wrong == []


def test_an_abandoned_experiment_says_why_and_changes_no_pinned_value() -> None:
    doc = experiment()
    if kept():
        pytest.skip("base-policy is kept")
    notes = doc.get("notes")
    assert isinstance(notes, str) and notes.strip(), "`notes` must say what was tried"
    assert doc.get("pinned_changes") == [], doc.get("pinned_changes")


def test_a_kept_experiment_lists_every_changed_digest_of_an_existing_test() -> None:
    doc = experiment()
    if not kept():
        pytest.skip("base-policy is abandoned")
    entries = doc.get("pinned_changes")
    assert isinstance(entries, list) and all(isinstance(e, str) for e in entries), entries
    old = measure_commit("baseline")
    new = added_commit(EXPERIMENT_FILE) or "HEAD"
    unlisted = {}
    for path in changed_tests(old, new):
        texts = unlisted_digests(
            digest_texts(git_show(old, path)), digest_texts(git_show(new, path)), entries
        )
        if texts:
            unlisted[path] = texts
    assert unlisted == {}, f"changed pinned digests missing from pinned_changes: {unlisted}"


# --------------------------------------------------------------------------- engines left behind


@pytest.mark.parametrize("seed", PROBE_SEEDS)
@pytest.mark.parametrize("engine", PROBE_ENGINES)
def test_the_idle_probe_passes_with_its_threshold_and_engines(engine: str, seed: int) -> None:
    threshold, function, found = probe_reading()
    assert threshold == PROBE_THRESHOLD_S, f"the idle probe threshold moved to {threshold}"
    assert found == {"engine": PROBE_ENGINES, "seed": PROBE_SEEDS}, found
    function(engine=engine, seed=seed)
    experiment()


@pytest.mark.parametrize("engine", BASE_ENGINES)
def test_the_seeded_strict_plan_is_valid_within_the_budget(
    engine: str, seeded_plans: dict[str, Any]
) -> None:
    plan = seeded_plans[engine]
    assert plan.assignments, "the seeded plan holds no assignment"
    assert plan_faults(seeded_problem(), plan, config().max_rollouts) == []
    experiment()
