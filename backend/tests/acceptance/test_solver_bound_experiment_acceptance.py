"""Acceptance tests for T21: the `solver-bound` experiment of the CP-SAT solver (SPEC 4.6, ADR-T4).

Frozen with the task.

Guarantees:

- `docs/bench/experiments/solver-bound.json` exists (strength of the proof and of the bound of the
  solver), of theme `solver`, and `node scripts/bench.mjs experiments --check` exits 0.
- Its `baseline` and `candidate` measures cover the ten scenarios for the engines `cpsat` and
  `auto`, with the scenario fingerprints of `docs/bench/before.json`; when the experiment is kept
  (`kept: true`) they also cover every other registered engine. They are one-pass measures:
  `seconds.passes` holds one value per scenario-engine pair, four at most for a remeasured pair.
- Kept: the verdict recomputed by `compare` is `keep`, every entry of its `candidate` measure has
  `status: "ok"`, and `sleep_ends` is 0 there in the strict scenarios. Abandoned: `notes` (a
  non-empty text) says what was tried and which measure degraded or did not move, and
  `pinned_changes` is empty.
- Kept: every pinned value an existing test reads that changed (a `PlannerConfig` default, the
  proof scope text, a precise plan) is listed in `pinned_changes`, with its old and new value.
- The `repro` profile stays deterministic: for each registered engine among `cpsat` and `auto`,
  two identical `POST plans` in profile `repro`, on two new applications loaded with the files of
  the scenario `home-small-strict`, give the same assignments. The bench is not run: the API is
  driven in process (`create_app` with `Settings.planner_overrides = {"max_rollouts": 200,
  "solver_window_days": 3, "solver_max_deterministic_time": 3.0}`), one test per engine, each
  under the pytest limit of 20 s.
- In those same plans the proof is coherent: `proof.kind` is `heuristic`, `feasible` or
  `optimal_window`; when `proof.bound` is present, `proof.gap_abs` is a number greater than or
  equal to 0; when `proof.kind` is `optimal_window`, `proof.gap_abs` is 0; no text of the plan
  outside the proof label contains "optimal".

Readings fixed here:

- The experiment file follows the shape of T02 (`planbench/experiments.py`): `baseline` and
  `candidate` are file names under `docs/bench/experiments/solver-bound/`, each a measure file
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
  formulation tried, the measure that degraded or did not move) is left to the human reader.
- "a `PlannerConfig` default that changed": the defaults of the dataclass `PlannerConfig` of
  `backend/src/clashpilot/planning/registry.py`, read with `ast` from git at the `commit` of the
  `baseline` measure (the code before the change) and at the `commit` of the `candidate` measure
  (the code measured after it), so that later tasks cannot change this reading. A field whose
  default differs, or that is gone, must be named in one entry of `pinned_changes` that also holds
  its old value (and its new value when the field still exists). A number is found written as
  Python prints it, or without its `.0`.
- "a proof scope text pinned by an existing test that changed": in each Python file of
  `backend/tests` that exists at the `commit` of the `baseline` measure and that git shows modified
  or deleted at the commit that added the experiment file (`HEAD` while git does not hold that
  file yet), the string constants, docstrings aside, that hold one of the words the frozen solver
  test reads in a scope ("fenêtre", "grille", "restreint"). A constant of the first commit that is
  gone at the second is an old value: one entry of `pinned_changes` must hold it as written,
  together with one of the constants of that kind the file gained (its new value) when it gained
  any. Both commits are fixed by the experiment, so later tasks cannot change this reading.
  Precise plans are only checked by the human reader (see the task report).
- "those same plans": the two `POST plans` answers of the determinism test, per engine; the plans
  of one engine are computed once for the tests of this file that read them.
- "stays deterministic", "the proof is coherent": these guarantees speak of the solver the
  experiment leaves (the change kept, or removed). Each of their tests first judges the plans of
  the code as it is, so a broken solver is named by its own assertion, then requires the recorded
  experiment: it is red until the experiment is done.
- "`proof.bound` is present": the `proof` object of the `POST plans` answer holds a `bound` that is
  not null (the API answers null for a proof without bound).
- "a number": a JSON number, finite; a boolean, a text or null is not one. So a present bound with
  an absent or null `gap_abs` is refused, and so is an `optimal_window` without `gap_abs`.
- "no text of the plan outside the proof label": every string value of the `POST plans` answer, the
  `proof` object excepted, matched against `optima[lu]` case ignored (as the frozen E09 test does).

Every helper that decides something is first checked on what the repository already holds:
`before.json` for the measure readers, `home-small-strict` for the strict reading and for the
plan readers (the plan of an engine this experiment does not touch, which they accept as it is
and refuse once broken by hand: a moved start, an unknown proof kind, a bound without a gap or
with a negative one, an `optimal_window` with a gap, a text saying optimal), the history of the
repository for the git readers (the commit that recorded `solver-window`, and the commit that
last modified `tests/unit/test_planning_solver.py`) and an empty experiments folder for the
command runner.
"""

from __future__ import annotations

import ast
import json
import math
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
BENCH = ROOT / "scripts" / "bench.mjs"
SCENARIOS = ROOT / "backend" / "planbench" / "scenarios"
BEFORE = ROOT / "docs" / "bench" / "before.json"
EXPERIMENTS = ROOT / "docs" / "bench" / "experiments"
EXPERIMENT_ID = "solver-bound"
EXPERIMENT = EXPERIMENTS / f"{EXPERIMENT_ID}.json"
EXPERIMENT_FILE = f"docs/bench/experiments/{EXPERIMENT_ID}.json"
REGISTRY = "backend/src/clashpilot/planning/registry.py"
TESTS = "backend/tests"
SCOPE_WORDS = ("fenêtre", "grille", "restreint")

# Witnesses read in the history: the commit that recorded the solver-window experiment, and the
# commit that modified the unit tests of the solver (the proof scope texts they pin did not move).
RECORDED_WINDOW = "0fbbe60d9fd7de221c8d16c80cc35f8cb5cd7f92"
SOLVER_TESTS = "backend/tests/unit/test_planning_solver.py"
SOLVER_TESTS_MODIFIED = "71b35d9283891e8715ad43fcf4a41fabb948870a"
PINNED_SCOPE = "fenêtre 3 j, grille 5 min, objectif discrétisé"

SOLVER_ENGINES = ("cpsat", "auto")
OTHER_ENGINES = ("rollout", "baseline")
SCENARIO = "home-small-strict"
OVERRIDES = {"max_rollouts": 200, "solver_window_days": 3, "solver_max_deterministic_time": 3.0}
PROOF_KINDS = ("heuristic", "feasible", "optimal_window")
OPTIMAL = re.compile(r"optima[lu]", re.IGNORECASE)
SCENARIO_FILES = ("scenario", "pack", "export", "manual", "schedule", "request")

Plan = dict[str, Any]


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
        "the solver-bound experiment has not been recorded"
    )
    doc = read_json(EXPERIMENT)
    assert isinstance(doc, dict), "the solver-bound experiment file must hold one JSON object"
    return doc


def measure_path(role: str) -> Path:
    name = experiment().get(role)
    assert isinstance(name, str) and name, f"the solver-bound experiment names no `{role}` file"
    path = EXPERIMENTS / EXPERIMENT_ID / name
    assert path.is_file(), f"the `{role}` measure {path.relative_to(ROOT).as_posix()} is missing"
    return path


def measure(role: str) -> dict[str, Any]:
    data = read_json(measure_path(role))
    assert isinstance(data, dict) and isinstance(data.get("scenarios"), dict), (
        f"the `{role}` measure of solver-bound is not a measure file"
    )
    return data


def kept() -> bool:
    value = experiment().get("kept")
    assert isinstance(value, bool), "`kept` of the solver-bound experiment must be a boolean"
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
    """`cpsat` and `auto`, plus, for a kept experiment, the registered engines before.json has."""
    engines = list(SOLVER_ENGINES)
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


# --------------------------------------------------------------------------- PlannerConfig defaults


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


def spellings(value: Any) -> list[str]:
    texts = [str(value)]
    if isinstance(value, float) and value.is_integer():
        texts.append(str(int(value)))
    return texts


def lists(entries: list[str], *needles: list[str]) -> bool:
    """One entry holds, for each group of spellings, at least one of them."""
    return any(all(any(text in entry for text in group) for group in needles) for entry in entries)


def measure_commit(role: str) -> str:
    commit = measure(role).get("commit")
    assert isinstance(commit, str) and commit, f"the `{role}` measure records no commit"
    return commit


# --------------------------------------------------------------------------- pinned scope texts


def scope_texts(source: str | None) -> set[str]:
    """The string constants of a test source that hold a scope word, docstrings aside."""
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
        and any(word in node.value.lower() for word in SCOPE_WORDS)
    }


def unlisted_scope_texts(old: set[str], new: set[str], entries: list[str]) -> list[str]:
    """The scope texts gone from `old` that no entry holds with one of those `new` gained."""
    gained = sorted(new - old)
    needles = [gained] if gained else []
    return [text for text in sorted(old - new) if not lists(entries, [text], *needles)]


# --------------------------------------------------------------------------- the API in process


def scenario_docs() -> dict[str, Any]:
    folder = SCENARIOS / SCENARIO
    return {name: read_json(folder / f"{name}.json") for name in SCENARIO_FILES}


def scenario_clock() -> int:
    return int(scenario_docs()["scenario"]["clock"])


def ok(response: Any, *statuses: int) -> Any:
    assert response.status_code in (statuses or (200,)), response.text
    return response.json()


def loaded(data_dir: Path) -> tuple[TestClient, str]:
    """A new application loaded with the scenario files, and the id of its village."""
    from clashpilot.api.app import create_app
    from clashpilot.settings import Settings

    docs = scenario_docs()
    data_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        data_dir=data_dir, frontend_dist=data_dir / "no-dist", planner_overrides=dict(OVERRIDES)
    )
    clock = scenario_clock()
    api = TestClient(create_app(settings, clock=lambda: clock))
    ok(api.post("/api/gamedata/packs", json=docs["pack"]), 200, 201)
    ok(api.put(f"/api/gamedata/packs/{docs['pack']['pack_id']}/active"))
    imported = ok(
        api.post(
            "/api/villages/import",
            content=json.dumps(docs["export"]).encode("utf-8"),
            headers={"content-type": "application/json"},
        ),
        200,
        201,
    )
    village: str = imported["village_id"]
    ok(api.put(f"/api/villages/{village}/manual", json=docs["manual"]))
    ok(api.put(f"/api/villages/{village}/schedule", json=docs["schedule"]))
    return api, village


def planned(data_dir: Path, engine: str) -> Plan:
    """A new application and one `POST plans` in `repro` for `engine`."""
    api, village = loaded(data_dir)
    body = {**scenario_docs()["request"], "engine": engine, "profile": "repro"}
    plan: Plan = ok(api.post(f"/api/villages/{village}/plans", json=body), 201)
    return plan


def strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def optimal_texts(plan: Plan) -> list[str]:
    """The texts of a plan, its `proof` object aside, that say optimal."""
    outside = {key: value for key, value in plan.items() if key != "proof"}
    return [text for text in strings(outside) if OPTIMAL.search(text)]


def rows(plan: Plan) -> list[list[Any]]:
    return sorted(
        [a["task_id"], a["lane"], a.get("lane_slot"), a["start"], a["end"]]
        for a in plan["assignments"]
    )


def registered(engine: str) -> None:
    if engine not in registered_engines():
        pytest.skip(f"engine {engine} is not registered")


# --------------------------------------------------------------------------- the proof


def is_number(value: Any) -> bool:
    """A finite JSON number: neither a boolean, a text nor null."""
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def proof_faults(proof: Any) -> list[str]:
    """What makes the `proof` object of a plan incoherent; empty for a coherent one."""
    if not isinstance(proof, dict):
        return [f"the proof is not an object: {proof!r}"]
    faults = []
    kind = proof.get("kind")
    gap = proof.get("gap_abs")
    if kind not in PROOF_KINDS:
        faults.append(f"proof.kind is {kind!r}, none of {PROOF_KINDS}")
    if proof.get("bound") is not None and not (is_number(gap) and gap >= 0):
        faults.append(
            f"proof.bound is {proof['bound']!r} and proof.gap_abs is {gap!r}, not a number >= 0"
        )
    if kind == "optimal_window" and not (is_number(gap) and gap == 0):
        faults.append(f"proof.kind is optimal_window and proof.gap_abs is {gap!r}, not 0")
    return faults


@pytest.fixture(scope="module", params=SOLVER_ENGINES)
def repro_plans(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> list[Plan]:
    """Two identical `POST plans` in `repro` on two new applications."""
    engine: str = request.param
    registered(engine)
    folder = tmp_path_factory.mktemp(f"repro-{engine}")
    return [planned(folder / "first", engine), planned(folder / "second", engine)]


# --------------------------------------------------------------------------- helper witnesses


def test_the_measure_readers_read_before_json() -> None:
    reference = before()
    assert len(reference["scenarios"]) == 10
    assert uncovered(reference, list(SOLVER_ENGINES)) == []
    counts = pass_counts(reference)
    assert counts[(SCENARIO, "cpsat")] == 3


def test_the_strict_reading_sees_home_small_strict() -> None:
    found = strict_scenarios()
    assert SCENARIO in found
    assert "home-small-progress" not in found


def test_the_planner_config_reader_reads_a_commit() -> None:
    defaults = config_defaults(RECORDED_WINDOW)
    assert defaults["solver_window_days"] == 14
    assert "solver_max_deterministic_time" in defaults


def test_the_git_readers_read_the_history() -> None:
    assert added_commit("docs/bench/experiments/solver-window.json") == RECORDED_WINDOW
    assert added_commit("docs/bench/experiments/never-recorded.json") is None
    before_it = f"{SOLVER_TESTS_MODIFIED}~1"
    assert SOLVER_TESTS in changed_tests(before_it, SOLVER_TESTS_MODIFIED)
    assert changed_tests(RECORDED_WINDOW, RECORDED_WINDOW) == []
    old = scope_texts(git_show(before_it, SOLVER_TESTS))
    new = scope_texts(git_show(SOLVER_TESTS_MODIFIED, SOLVER_TESTS))
    assert PINNED_SCOPE in old
    assert unlisted_scope_texts(old, new, []) == []
    assert scope_texts(git_show(RECORDED_WINDOW, "backend/tests/never_written.py")) == set()


def test_the_scope_reader_tells_a_listed_change_from_an_unlisted_one() -> None:
    source = 'def check():\n    """fenêtre in a docstring."""\n    return ["{}", "other"]\n'
    old = scope_texts(source.replace("{}", PINNED_SCOPE))
    new = scope_texts(source.replace("{}", "fenêtre 3 j, grille 1 min"))
    assert old == {PINNED_SCOPE}
    assert unlisted_scope_texts(old, old, []) == []
    assert unlisted_scope_texts(old, new, []) == [PINNED_SCOPE]
    assert unlisted_scope_texts(old, new, [f"scope: {PINNED_SCOPE} -> other"]) == [PINNED_SCOPE]
    listed = [f"scope: {PINNED_SCOPE} -> fenêtre 3 j, grille 1 min"]
    assert unlisted_scope_texts(old, new, listed) == []
    assert unlisted_scope_texts(old, set(), [f"scope {PINNED_SCOPE} removed"]) == []


def test_the_mention_reader_finds_a_field_with_its_values() -> None:
    entries = ["solver_grid_s: 300 -> 60", "other"]
    assert lists(entries, ["solver_grid_s"], spellings(300), spellings(60))
    assert lists(["x 20 -> 40"], ["x"], spellings(20.0), spellings(40.0))
    assert not lists(entries, ["solver_grid_s"], spellings(120))


def test_the_check_command_runs_on_an_empty_folder(tmp_path: Path) -> None:
    result = bench("experiments", "--check", "--dir", tmp_path)
    assert result.returncode == 0, described(result)


def test_the_proof_reader_tells_a_coherent_proof_from_a_broken_one() -> None:
    assert proof_faults({"kind": "heuristic", "objective": 0.5}) == []
    assert proof_faults({"kind": "heuristic", "bound": None, "gap_abs": None}) == []
    assert proof_faults({"kind": "feasible", "bound": None, "gap_abs": None}) == []
    assert proof_faults({"kind": "feasible", "bound": 0.9, "gap_abs": 0.1}) == []
    assert proof_faults({"kind": "feasible", "bound": 0.9, "gap_abs": 0}) == []
    assert proof_faults({"kind": "feasible", "bound": 0, "gap_abs": 0.0}) == []
    assert proof_faults({"kind": "optimal_window", "bound": 0.9, "gap_abs": 0.0}) == []
    assert proof_faults({"kind": "optimal_window", "gap_abs": 0}) == []

    assert len(proof_faults(None)) == 1
    assert len(proof_faults({"kind": "optimal", "bound": None, "gap_abs": None})) == 1
    assert len(proof_faults({"bound": None})) == 1
    assert len(proof_faults({"kind": "feasible", "bound": 0.9})) == 1
    assert len(proof_faults({"kind": "feasible", "bound": 0.9, "gap_abs": None})) == 1
    assert len(proof_faults({"kind": "feasible", "bound": 0.9, "gap_abs": -0.001})) == 1
    assert len(proof_faults({"kind": "feasible", "bound": 0.9, "gap_abs": "0"})) == 1
    assert len(proof_faults({"kind": "feasible", "bound": 0.9, "gap_abs": True})) == 1
    assert len(proof_faults({"kind": "feasible", "bound": 0.9, "gap_abs": float("nan")})) == 1
    assert len(proof_faults({"kind": "optimal_window", "bound": 0.9, "gap_abs": 0.001})) == 1
    assert len(proof_faults({"kind": "optimal_window", "bound": None, "gap_abs": None})) == 1
    assert len(proof_faults({"kind": "optimal_window", "bound": 0.9, "gap_abs": None})) == 2
    assert len(proof_faults({"kind": "optimal", "bound": 0.9, "gap_abs": -1})) == 2


def test_the_plan_readers_accept_the_plan_of_another_engine(tmp_path: Path) -> None:
    engine = next((name for name in OTHER_ENGINES if name in registered_engines()), None)
    if engine is None:
        pytest.skip("no engine outside the solver is registered")
    plan = planned(tmp_path, engine)
    assert plan["assignments"], "the scenario plan holds no assignment"
    assert proof_faults(plan["proof"]) == []
    assert optimal_texts(plan) == []


def test_the_plan_readers_refuse_a_broken_plan(tmp_path: Path) -> None:
    """Each reading a plan test asserts answers otherwise on a plan broken by hand."""
    engine = next((name for name in OTHER_ENGINES if name in registered_engines()), None)
    if engine is None:
        pytest.skip("no engine outside the solver is registered")
    plan = planned(tmp_path, engine)
    first = plan["assignments"][0]

    def moved(**change: int) -> Plan:
        copy: Plan = json.loads(json.dumps(plan))
        copy["assignments"][0].update(change)
        return copy

    def proved(**change: Any) -> Any:
        return {**plan["proof"], **change}

    assert rows(moved()) == rows(plan)
    assert rows(moved(start=first["start"] + 60, end=first["end"] + 60)) != rows(plan)
    assert proof_faults(proved()) == []
    assert len(proof_faults(proved(kind="optimal"))) == 1
    assert len(proof_faults(proved(bound=plan["proof"]["objective"], gap_abs=None))) == 1
    assert len(proof_faults(proved(bound=plan["proof"]["objective"], gap_abs=-0.5))) == 1
    assert len(proof_faults(proved(kind="optimal_window", bound=None, gap_abs=0.5))) == 1
    assert proof_faults(proved(kind="optimal_window", bound=None, gap_abs=0.0)) == []
    assert optimal_texts({**plan, "warnings": [*plan["warnings"], "plan optimal"]}) == [
        "plan optimal"
    ]
    assert optimal_texts({**plan, "proof": {"kind": "optimal_window"}}) == []


# --------------------------------------------------------------------------- the experiment file


def test_the_experiment_file_exists_with_theme_solver() -> None:
    doc = experiment()
    assert doc.get("id") == EXPERIMENT_ID, doc.get("id")
    assert doc.get("theme") == "solver", doc.get("theme")


def test_the_experiments_check_exits_0() -> None:
    experiment()
    result = bench("experiments", "--check")
    assert result.returncode == 0, described(result)


@pytest.mark.parametrize("role", ["baseline", "candidate"])
def test_each_measure_covers_the_ten_scenarios_for_cpsat_and_auto(role: str) -> None:
    assert uncovered(measure(role), list(SOLVER_ENGINES)) == []


@pytest.mark.parametrize("role", ["baseline", "candidate"])
def test_a_kept_experiment_covers_every_registered_engine(role: str) -> None:
    if not kept():
        pytest.skip("solver-bound is abandoned: cpsat and auto are enough")
    assert uncovered(measure(role), required_engines()) == []


@pytest.mark.parametrize("role", ["baseline", "candidate"])
def test_each_measure_is_a_one_pass_measure(role: str) -> None:
    counts = pass_counts(measure(role))
    assert counts, f"the `{role}` measure of solver-bound holds no pair"
    wrong = {f"{s} {e}": n for (s, e), n in counts.items() if not 1 <= n <= 4}
    assert wrong == {}, f"`seconds.passes` must hold one to four values: {wrong}"


# --------------------------------------------------------------------------- kept or abandoned


def test_a_kept_experiment_has_a_keep_verdict_recomputed_by_compare() -> None:
    if not kept():
        pytest.skip("solver-bound is abandoned")
    result = compared(measure_path("baseline"), measure_path("candidate"))
    assert result["verdict"] == "keep", result


def test_a_kept_experiment_has_only_ok_candidate_entries() -> None:
    if not kept():
        pytest.skip("solver-bound is abandoned")
    wrong = [f"{s} {e}" for s, e, entry in pairs(measure("candidate")) if entry["status"] != "ok"]
    assert wrong == []


def test_a_kept_experiment_ends_nothing_in_sleep_in_the_strict_scenarios() -> None:
    if not kept():
        pytest.skip("solver-bound is abandoned")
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
        pytest.skip("solver-bound is kept")
    notes = doc.get("notes")
    assert isinstance(notes, str) and notes.strip(), "`notes` must say what was tried"
    assert doc.get("pinned_changes") == [], doc.get("pinned_changes")


def test_a_kept_experiment_lists_every_changed_planner_config_default() -> None:
    doc = experiment()
    if not kept():
        pytest.skip("solver-bound is abandoned")
    entries = doc.get("pinned_changes")
    assert isinstance(entries, list) and all(isinstance(e, str) for e in entries), entries
    old = config_defaults(measure_commit("baseline"))
    new = config_defaults(measure_commit("candidate"))
    unlisted = []
    for field, value in old.items():
        if field in new and new[field] == value:
            continue
        needles = [[field], spellings(value)]
        if field in new:
            needles.append(spellings(new[field]))
        if not lists(entries, *needles):
            unlisted.append(f"{field}: {value!r} -> {new.get(field, 'removed')!r}")
    assert unlisted == [], f"changed PlannerConfig defaults missing from pinned_changes: {unlisted}"


def test_a_kept_experiment_lists_every_changed_scope_text_of_an_existing_test() -> None:
    doc = experiment()
    if not kept():
        pytest.skip("solver-bound is abandoned")
    entries = doc.get("pinned_changes")
    assert isinstance(entries, list) and all(isinstance(e, str) for e in entries), entries
    old = measure_commit("baseline")
    new = added_commit(EXPERIMENT_FILE) or "HEAD"
    unlisted = {}
    for path in changed_tests(old, new):
        texts = unlisted_scope_texts(
            scope_texts(git_show(old, path)), scope_texts(git_show(new, path)), entries
        )
        if texts:
            unlisted[path] = texts
    assert unlisted == {}, f"changed proof scope texts missing from pinned_changes: {unlisted}"


# --------------------------------------------------------------------------- repro plans


def test_repro_plans_on_two_new_applications_are_identical(repro_plans: list[Plan]) -> None:
    first, second = repro_plans
    assert first["assignments"], "the scenario plan holds no assignment"
    assert rows(first) == rows(second)
    experiment()


def test_the_proof_of_those_plans_is_coherent(repro_plans: list[Plan]) -> None:
    for plan in repro_plans:
        assert proof_faults(plan.get("proof")) == []
    experiment()


def test_no_text_of_those_plans_outside_the_proof_says_optimal(repro_plans: list[Plan]) -> None:
    for plan in repro_plans:
        assert optimal_texts(plan) == []
    experiment()
