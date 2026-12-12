"""Acceptance tests for T13: the `solver-window` experiment of the CP-SAT solver (SPEC 4.6, ADR-T4).

Frozen with the task.

Guarantees:

- `docs/bench/experiments/solver-window.json` exists, of theme `solver`, and `node scripts/bench.mjs
  experiments --check` exits 0.
- Its `baseline` and `candidate` measures cover the ten scenarios for the engines `cpsat` and
  `auto`, with the scenario fingerprints of `docs/bench/before.json`; when the experiment is kept
  (`kept: true`) they also cover every other registered engine. They are one-pass measures:
  `seconds.passes` holds one value per scenario-engine pair, four at most for a remeasured pair.
- Kept: the verdict recomputed by `compare` is `keep` (something improved, nothing degraded on any
  scenario nor engine), every entry of its `candidate` measure has `status: "ok"`, and
  `sleep_ends` is 0 there in the strict scenarios. Abandoned: `notes` (a non-empty text) says the
  values tried and which measure degraded or did not move, and `pinned_changes` is empty.
- Kept: every pinned value an existing test reads that changed (a `PlannerConfig` default, the
  proof scope text, a precise plan) is listed in `pinned_changes`, with its old and new value.
- The `repro` profile stays deterministic: for each registered engine among `cpsat` and `auto`,
  two identical `POST plans` in profile `repro`, on two new applications loaded with the files of
  the scenario `home-small-strict`, give the same assignments. The bench is not run: the API is
  driven in process (`create_app` with `Settings.planner_overrides = {"max_rollouts": 200,
  "solver_window_days": 3, "solver_max_deterministic_time": 3.0}`), one test per engine, each
  under the pytest limit of 20 s.
- In those plans the proof scope text (`proof.scope`) is a non-empty text, and no text of the plan
  outside the proof label contains "optimal".

Readings fixed here:

- The experiment file follows the shape of T02 (`planbench/experiments.py`): `baseline` and
  `candidate` are file names under `docs/bench/experiments/solver-window/`, each a measure file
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
  --json` (the T02 shape: `verdict`, `improved`, `degraded`).
- "the strict scenarios": the scenarios whose `schedule.json` policy mode is `strict`.
- "the values tried" (abandoned): `notes` holds at least one digit (a window in days, a model size
  threshold); which measure degraded or did not move is free text, left to the human reader.
- "a `PlannerConfig` default that changed": the defaults of the dataclass `PlannerConfig` of
  `backend/src/clashpilot/planning/registry.py`, read with `ast` from git at the `commit` of the
  `baseline` measure (the code before the change) and at the `commit` of the `candidate` measure
  (the code measured after it), so that later tasks cannot change this reading. A field whose
  default differs, or that is gone, must be named in one entry of `pinned_changes` that also holds
  its old value (and its new value when the field still exists). A number is found written as
  Python prints it, or without its `.0`. The proof scope text and precise plans are only checked by
  the human reader (see the task report).
- "no text of the plan outside the proof label": every string value of the `POST plans` answer, the
  `proof` object excepted, matched against `optima[lu]` case ignored (as the frozen E09 test does).

Every helper that decides something is first checked on what the repository already holds:
`before.json` for the measure readers, `home-small-strict` for the strict reading, the current
`HEAD` for the `PlannerConfig` reader and an empty experiments folder for the command runner.
"""

from __future__ import annotations

import ast
import json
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
EXPERIMENT_ID = "solver-window"
EXPERIMENT = EXPERIMENTS / f"{EXPERIMENT_ID}.json"
REGISTRY = "backend/src/clashpilot/planning/registry.py"

SOLVER_ENGINES = ("cpsat", "auto")
SCENARIO = "home-small-strict"
OVERRIDES = {"max_rollouts": 200, "solver_window_days": 3, "solver_max_deterministic_time": 3.0}
OPTIMAL = re.compile(r"optima[lu]", re.IGNORECASE)
SCENARIO_FILES = ("scenario", "pack", "export", "manual", "schedule", "request")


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


def git_show(commit: str, path: str) -> str | None:
    done = subprocess.run(
        ["git", "show", f"{commit}:{path}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=19,
        check=False,
    )
    return done.stdout if done.returncode == 0 else None


# --------------------------------------------------------------------------- measure files


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def before() -> dict[str, Any]:
    data: dict[str, Any] = read_json(BEFORE)
    return data


def experiment() -> dict[str, Any]:
    assert EXPERIMENT.is_file(), (
        f"{EXPERIMENT.relative_to(ROOT).as_posix()} is missing: "
        "the solver-window experiment has not been recorded"
    )
    doc = read_json(EXPERIMENT)
    assert isinstance(doc, dict), "the solver-window experiment file must hold one JSON object"
    return doc


def measure_path(role: str) -> Path:
    name = experiment().get(role)
    assert isinstance(name, str) and name, f"the solver-window experiment names no `{role}` file"
    path = EXPERIMENTS / EXPERIMENT_ID / name
    assert path.is_file(), f"the `{role}` measure {path.relative_to(ROOT).as_posix()} is missing"
    return path


def measure(role: str) -> dict[str, Any]:
    data = read_json(measure_path(role))
    assert isinstance(data, dict) and isinstance(data.get("scenarios"), dict), (
        f"the `{role}` measure of solver-window is not a measure file"
    )
    return data


def kept() -> bool:
    value = experiment().get("kept")
    assert isinstance(value, bool), "`kept` of the solver-window experiment must be a boolean"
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


# --------------------------------------------------------------------------- the API in process


def scenario_docs() -> dict[str, Any]:
    folder = SCENARIOS / SCENARIO
    return {name: read_json(folder / f"{name}.json") for name in SCENARIO_FILES}


def ok(response: Any, *statuses: int) -> Any:
    assert response.status_code in (statuses or (200,)), response.text
    return response.json()


def planned(data_dir: Path, engine: str) -> dict[str, Any]:
    """A new application loaded with the scenario files, then one `POST plans` in `repro`."""
    from clashpilot.api.app import create_app
    from clashpilot.settings import Settings

    docs = scenario_docs()
    data_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        data_dir=data_dir, frontend_dist=data_dir / "no-dist", planner_overrides=dict(OVERRIDES)
    )
    clock = int(docs["scenario"]["clock"])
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
    village = imported["village_id"]
    ok(api.put(f"/api/villages/{village}/manual", json=docs["manual"]))
    ok(api.put(f"/api/villages/{village}/schedule", json=docs["schedule"]))
    body = {**docs["request"], "engine": engine, "profile": "repro"}
    plan: dict[str, Any] = ok(api.post(f"/api/villages/{village}/plans", json=body), 201)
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


def rows(plan: dict[str, Any]) -> list[list[Any]]:
    return sorted(
        [a["task_id"], a["lane"], a.get("lane_slot"), a["start"], a["end"]]
        for a in plan["assignments"]
    )


def registered(engine: str) -> None:
    if engine not in registered_engines():
        pytest.skip(f"engine {engine} is not registered")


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


def test_the_planner_config_reader_reads_head() -> None:
    defaults = config_defaults("HEAD")
    assert "solver_window_days" in defaults
    assert "solver_max_deterministic_time" in defaults


def test_the_mention_reader_finds_a_field_with_its_values() -> None:
    entries = ["solver_window_days: 14 -> 28", "other"]
    assert lists(entries, ["solver_window_days"], spellings(14), spellings(28))
    assert lists(["x 20 -> 40"], ["x"], spellings(20.0), spellings(40.0))
    assert not lists(entries, ["solver_window_days"], spellings(7))


def test_the_check_command_runs_on_an_empty_folder(tmp_path: Path) -> None:
    result = bench("experiments", "--check", "--dir", tmp_path)
    assert result.returncode == 0, described(result)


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
        pytest.skip("solver-window is abandoned: cpsat and auto are enough")
    assert uncovered(measure(role), required_engines()) == []


@pytest.mark.parametrize("role", ["baseline", "candidate"])
def test_each_measure_is_a_one_pass_measure(role: str) -> None:
    counts = pass_counts(measure(role))
    assert counts, f"the `{role}` measure of solver-window holds no pair"
    wrong = {f"{s} {e}": n for (s, e), n in counts.items() if not 1 <= n <= 4}
    assert wrong == {}, f"`seconds.passes` must hold one to four values: {wrong}"


# --------------------------------------------------------------------------- kept or abandoned


def test_a_kept_experiment_has_a_keep_verdict_recomputed_by_compare() -> None:
    if not kept():
        pytest.skip("solver-window is abandoned")
    result = compared(measure_path("baseline"), measure_path("candidate"))
    assert result["verdict"] == "keep", result
    assert result["improved"], result
    assert result["degraded"] == [], result["degraded"]


def test_a_kept_experiment_has_only_ok_candidate_entries() -> None:
    if not kept():
        pytest.skip("solver-window is abandoned")
    wrong = [f"{s} {e}" for s, e, entry in pairs(measure("candidate")) if entry["status"] != "ok"]
    assert wrong == []


def test_a_kept_experiment_ends_nothing_in_sleep_in_the_strict_scenarios() -> None:
    if not kept():
        pytest.skip("solver-window is abandoned")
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
        pytest.skip("solver-window is kept")
    notes = doc.get("notes")
    assert isinstance(notes, str) and notes.strip(), "`notes` must say the values tried"
    assert re.search(r"\d", notes), f"`notes` names no value tried: {notes!r}"
    assert doc.get("pinned_changes") == [], doc.get("pinned_changes")


def test_a_kept_experiment_lists_every_changed_planner_config_default() -> None:
    doc = experiment()
    if not kept():
        pytest.skip("solver-window is abandoned")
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


# --------------------------------------------------------------------------- repro determinism


@pytest.mark.parametrize("engine", SOLVER_ENGINES)
def test_repro_plans_on_two_new_applications_are_identical(engine: str, tmp_path: Path) -> None:
    registered(engine)
    first = planned(tmp_path / "first", engine)
    second = planned(tmp_path / "second", engine)

    assert first["assignments"], "the scenario plan holds no assignment"
    assert rows(first) == rows(second)

    for plan in (first, second):
        scope = plan["proof"].get("scope")
        assert isinstance(scope, str) and scope.strip(), plan["proof"]
        outside = {key: value for key, value in plan.items() if key != "proof"}
        for text in strings(outside):
            assert not OPTIMAL.search(text), text
