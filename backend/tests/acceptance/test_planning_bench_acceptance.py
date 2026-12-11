"""Acceptance tests for T01: the planning bench `planbench` and the "before" measure.

SPEC section 4.6 and ADR-T3.

Frozen with the task. They drive the bench through its command line, `node scripts/bench.mjs
<command>` from the repository root, and import `backend/planbench` in process for the pure
functions. `backend/tests/acceptance/` has no conftest: the functions below put `backend/` on
`sys.path` themselves. Every `run` and `local` call passes `--work-dir` inside the pytest temp
folder, so the verification never fills `data/bench/tmp/`. The only commands launched are
`run --quick`, `run` on one small scenario with `baseline` (pytest stops a test at 20 s) and
`local` with `--engine baseline`.

Shapes that the task text leaves open are fixed here:

- A measure file (`--out` of `run`, `docs/bench/before.json`) is a JSON object:
  `{"format": "planbench/1", "commit": <sha>, "scenarios": {<id>: {"tasks": <int>, "engines":
  {<engine>: <entry>}}}, "informational": {"tracked": {"scenarios": <same shape>}},
  "maintainability": {...}}`. An entry is `{"status": "ok", "fingerprint", "quality": {"planned",
  "goal_finish_s", "idle_s": {<lane>: <int>}, "sleep_ends", "logins_per_day"}, "proof": {"kind",
  ...}, "score", "seconds": {"median", "passes": [...]}}` or `{"status": "error", "message": <text>,
  ...}`. `idle_s` holds one integer per lane of the scenario's `scenario.json`; `goal_finish_s` is
  an integer (null only when the goal is not planned).
- `planbench.scenarios.fingerprint(folder: Path) -> str` gives the fingerprint of a scenario folder:
  64 lowercase hexadecimal characters.
- `planbench.metrics` (pure, assignments are dicts carrying `task_id`, `lane`, `start`, `end` in
  epoch seconds):
  `idle_s(assignments, lanes: dict[str, int], now: int) -> dict[str, int]`,
  `sleep_ends(assignments, windows: list[tuple[int, int]]) -> int`,
  `logins_per_day(assignments, days: float) -> float`,
  `goal_finish_s(assignments, target: str | None) -> int | None` (`target` is the task id of the
  aimed town hall level, None when the scenario aims at every task). The hand-written cases keep
  their values away from every bound, so the reading of an end on a window edge or of the 900 s
  grouping (from the first start of a group, from the previous start or by 900 s slot) does not
  matter; `goal_finish_s` is checked with `now = 0`.
- `maintainability --root <folder> --out <file>` writes one object `{"files", "loc", "functions",
  "complexity_sum", "complexity_max"}` for the Python files under the folder; complexity is per
  function (sum and max over functions), a boolean operator node with two operands counts 1.
- `local` takes the `--engine` option of `run`; it is measured here with `baseline` alone. Its
  output names every measured village id. The working copy of the database keeps its name
  `clashpilot.db` somewhere under the new work folder.
- `summary <file>` prints one line per scenario-engine pair holding the scenario id and the engine
  name as whitespace-separated tokens, followed by the values of the pair.

The feature imports are local to the functions below, so that each guarantee fails on its own for as
long as the feature does not exist.
"""

from __future__ import annotations

import copy
import importlib
import json
import re
import shutil
import statistics
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from fastapi.testclient import TestClient

from clashpilot.api.app import create_app
from clashpilot.settings import Settings

ROOT = Path(__file__).resolve().parents[3]
BACKEND = ROOT / "backend"
BENCH = ROOT / "scripts" / "bench.mjs"
SCENARIOS = BACKEND / "planbench" / "scenarios"
BEFORE = ROOT / "docs" / "bench" / "before.json"

FORMAT = "planbench/1"
SCENARIO_IDS = (
    "home-small-progress",
    "home-small-strict",
    "home-medium-th-strict",
    "home-large-strict",
    "home-xlarge-progress",
    "home-events-strict",
    "home-war-cwl",
    "home-magic-items",
    "builder-small-strict",
    "builder-medium-progress",
)
SCENARIO_FILES = (
    "scenario.json",
    "pack.json",
    "export.json",
    "manual.json",
    "schedule.json",
    "request.json",
)
ENGINES = ("baseline", "rollout", "cpsat", "auto")
QUICK_SCENARIOS = ("home-small-strict", "builder-small-strict")
QUICK_ENGINES = ("baseline", "rollout")
QUICK_PAIRS = tuple((sid, engine) for sid in QUICK_SCENARIOS for engine in QUICK_ENGINES)

MANUAL_KEYS = {"builders_total", "builder_base_builders", "magic_items", "events"}
EVENT_KEYS = {"label", "start", "end", "lane", "duration_pct", "base"}
REQUEST_KEYS = {
    "horizon_days",
    "strategy",
    "composition",
    "goal",
    "war_windows",
    "critical_path",
    "town_hall_skip_lanes",
    "composition_first",
    "base",
}
QUALITY_KEYS = ("planned", "goal_finish_s", "idle_s", "sleep_ends", "logins_per_day")
SIZE_KEYS = ("files", "loc", "functions", "complexity_sum", "complexity_max")
SHA256 = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{7,40}")
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


# --------------------------------------------------------------------------- feature modules


def planbench(name: str) -> ModuleType:
    """`backend/planbench/<name>.py`, imported with `backend/` on `sys.path`."""
    assert (BACKEND / "planbench" / "__init__.py").is_file(), "backend/planbench is missing"
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    return importlib.import_module(f"planbench.{name}")


def fingerprint(folder: Path) -> str:
    return str(planbench("scenarios").fingerprint(folder))


def metrics() -> ModuleType:
    return planbench("metrics")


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


def succeeded(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode == 0, (
        f"exit {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )


def read_json(path: Path) -> Any:
    assert path.is_file(), f"{path} was not written"
    return json.loads(path.read_text(encoding="utf-8"))


def entry(data: dict[str, Any], scenario_id: str, engine: str) -> dict[str, Any]:
    scenarios = data.get("scenarios")
    assert isinstance(scenarios, dict), "the measure file has no `scenarios` object"
    assert scenario_id in scenarios, f"scenario {scenario_id} is not measured"
    engines = scenarios[scenario_id].get("engines")
    assert isinstance(engines, dict), f"scenario {scenario_id} has no `engines` object"
    assert engine in engines, f"engine {engine} is not measured on {scenario_id}"
    value = engines[engine]
    assert isinstance(value, dict)
    return value


def pairs(data: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {
        (scenario_id, engine): value
        for scenario_id, scenario in data["scenarios"].items()
        for engine, value in scenario["engines"].items()
    }


def is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def subfolders(folder: Path) -> set[str]:
    return {child.name for child in folder.iterdir() if child.is_dir()}


def tree(folder: Path, *, skip: Path | None = None) -> dict[str, bytes]:
    """Relative path -> bytes of every file under `folder`, except those under `skip`."""
    files: dict[str, bytes] = {}
    for path in folder.rglob("*"):
        if skip is not None and path.is_relative_to(skip):
            continue
        if path.is_file():
            files[path.relative_to(folder).as_posix()] = path.read_bytes()
    return files


def prepared_work_dir(folder: Path) -> Path:
    """A work folder already holding a subfolder (with a file) and a file."""
    (folder / "earlier").mkdir(parents=True)
    (folder / "earlier" / "note.txt").write_bytes(b"kept\n")
    (folder / "earlier.txt").write_bytes(b"kept too\n")
    return folder


def scenario_doc(scenario_id: str, name: str = "scenario.json") -> Any:
    path = SCENARIOS / scenario_id / name
    assert path.is_file(), f"{path.relative_to(ROOT).as_posix()} is missing"
    return json.loads(path.read_text(encoding="utf-8"))


def check_ok_entry(value: dict[str, Any], lanes: set[str] | None = None) -> None:
    assert value.get("status") == "ok", value
    assert isinstance(value.get("fingerprint"), str)
    assert SHA256.fullmatch(value["fingerprint"]), value["fingerprint"]
    quality = value.get("quality")
    assert isinstance(quality, dict)
    for key in QUALITY_KEYS:
        assert key in quality, f"quality.{key} is missing"
    assert is_int(quality["planned"])
    assert quality["goal_finish_s"] is None or is_int(quality["goal_finish_s"])
    assert isinstance(quality["idle_s"], dict) and quality["idle_s"]
    assert all(is_int(idle) for idle in quality["idle_s"].values()), quality["idle_s"]
    if lanes is not None:
        assert set(quality["idle_s"]) == lanes
    assert is_int(quality["sleep_ends"])
    assert is_number(quality["logins_per_day"])
    proof = value.get("proof")
    assert isinstance(proof, dict) and isinstance(proof.get("kind"), str) and proof["kind"]
    assert "score" in value
    seconds = value.get("seconds")
    assert isinstance(seconds, dict)
    assert is_number(seconds.get("median")) and seconds["median"] > 0, seconds
    passes = seconds.get("passes")
    assert isinstance(passes, list) and passes, seconds
    assert all(is_number(each) for each in passes), seconds


# --------------------------------------------------------------------------- shared quick run


@pytest.fixture(scope="module")
def quick(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """One `run --quick` into a prepared work folder; listings taken before and after."""
    base = tmp_path_factory.mktemp("bench-quick")
    work = prepared_work_dir(base / "work")
    before = {"folders": subfolders(work), "tree": tree(work)}
    out = base / "quick.json"
    result = bench("run", "--quick", "--work-dir", work, "--out", out)
    succeeded(result)
    return {"out": out, "work": work, "before": before, "data": read_json(out)}


def pair_key() -> tuple[str, str]:
    return ("home-small-strict", "baseline")


def new_dir(folder: Path) -> Path:
    folder.mkdir(parents=True)
    return folder


def copy_of_quick(quick: dict[str, Any], folder: Path, name: str = "measure.json") -> Path:
    target = folder / name
    target.write_bytes(quick["out"].read_bytes())
    return target


# --------------------------------------------------------------------------- run --quick


def test_quick_run_writes_every_measure_of_the_four_pairs(quick: dict[str, Any]) -> None:
    data = quick["data"]
    assert data.get("format") == FORMAT
    for scenario_id, engine in QUICK_PAIRS:
        lanes = set(scenario_doc(scenario_id)["lanes"])
        check_ok_entry(entry(data, scenario_id, engine), lanes)


def test_two_quick_runs_give_the_same_fingerprint_quality_and_proof(
    quick: dict[str, Any], tmp_path: Path
) -> None:
    out = tmp_path / "again.json"
    succeeded(bench("run", "--quick", "--work-dir", new_dir(tmp_path / "work"), "--out", out))
    again = read_json(out)
    for scenario_id, engine in QUICK_PAIRS:
        first = entry(quick["data"], scenario_id, engine)
        second = entry(again, scenario_id, engine)
        for key in ("fingerprint", "quality", "proof"):
            assert second[key] == first[key], (scenario_id, engine, key)


# --------------------------------------------------------------------------- scenario files


def test_the_ten_scenario_folders_hold_their_six_files() -> None:
    for scenario_id in SCENARIO_IDS:
        folder = SCENARIOS / scenario_id
        for name in SCENARIO_FILES:
            assert (folder / name).is_file(), f"{scenario_id}/{name} is missing"


def test_each_scenario_declares_village_lanes_goal_clock_and_tasks() -> None:
    for scenario_id in SCENARIO_IDS:
        doc = scenario_doc(scenario_id)
        assert doc.get("village") in ("home", "builder"), (scenario_id, doc.get("village"))
        lanes = doc.get("lanes")
        assert isinstance(lanes, dict) and lanes, (scenario_id, lanes)
        assert all(isinstance(lane, str) for lane in lanes), lanes
        assert all(is_int(size) and size >= 1 for size in lanes.values()), (scenario_id, lanes)
        assert doc.get("goal") in ("town_hall", "all"), (scenario_id, doc.get("goal"))
        assert is_int(doc.get("clock")), (scenario_id, doc.get("clock"))
        assert is_int(doc.get("tasks")) and doc["tasks"] >= 1, (scenario_id, doc.get("tasks"))
    assert scenario_doc("home-large-strict")["tasks"] >= 300
    assert scenario_doc("home-xlarge-progress")["tasks"] >= 400


def test_scenario_inputs_only_hold_time_keys() -> None:
    for scenario_id in SCENARIO_IDS:
        manual = scenario_doc(scenario_id, "manual.json")
        assert isinstance(manual, dict)
        assert set(manual) <= MANUAL_KEYS, (scenario_id, sorted(set(manual) - MANUAL_KEYS))
        for event in manual.get("events", []):
            assert isinstance(event, dict)
            assert set(event) <= EVENT_KEYS, (scenario_id, sorted(set(event) - EVENT_KEYS))
        request = scenario_doc(scenario_id, "request.json")
        assert isinstance(request, dict)
        assert set(request) <= REQUEST_KEYS, (scenario_id, sorted(set(request) - REQUEST_KEYS))


# --------------------------------------------------------------------------- fingerprint


def reordered(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: reordered(value[key]) for key in reversed(list(value))}
    if isinstance(value, list):
        return [reordered(item) for item in value]
    return value


def first_level_row(pack: Any) -> dict[str, Any]:
    for row in pack.get("levels", []):
        if isinstance(row, dict) and is_int(row.get("duration_s")):
            return row
    raise AssertionError("the pack has no level row with a duration")


def test_fingerprint_follows_content_not_key_order(tmp_path: Path) -> None:
    source = SCENARIOS / "home-small-strict"
    assert source.is_dir(), "scenario home-small-strict is missing"
    original = fingerprint(source)
    assert SHA256.fullmatch(original), original

    reordered_copy = tmp_path / "reordered"
    shutil.copytree(source, reordered_copy)
    for name in SCENARIO_FILES:
        path = reordered_copy / name
        doc = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(json.dumps(reordered(doc), indent=4), encoding="utf-8")
    assert fingerprint(reordered_copy) == original

    changed = tmp_path / "changed"
    shutil.copytree(source, changed)
    pack = json.loads((changed / "pack.json").read_text(encoding="utf-8"))
    row = first_level_row(pack)
    row["duration_s"] += 1
    (changed / "pack.json").write_text(json.dumps(pack), encoding="utf-8")
    assert fingerprint(changed) != original


# --------------------------------------------------------------------------- merge of --out


def test_run_out_replaces_only_the_measured_pair(quick: dict[str, Any], tmp_path: Path) -> None:
    target = copy_of_quick(quick, tmp_path)
    data = read_json(target)
    pair = entry(data, *pair_key())
    pair["seconds"] = {"median": 1000.0, "passes": [1000.0, 1000.0, 1000.0]}
    target.write_text(json.dumps(data), encoding="utf-8")

    result = bench(
        "run",
        "--scenario",
        "home-small-strict",
        "--engine",
        "baseline",
        "--passes",
        "1",
        "--work-dir",
        new_dir(tmp_path / "work"),
        "--out",
        target,
    )
    succeeded(result)
    after = read_json(target)
    replaced = entry(after, *pair_key())
    check_ok_entry(replaced)
    assert len(replaced["seconds"]["passes"]) == 1, replaced["seconds"]
    assert replaced["seconds"]["median"] != 1000.0
    for key in ("fingerprint", "quality", "proof"):
        assert replaced[key] == pair[key], key
    others_before = {key: value for key, value in pairs(data).items() if key != pair_key()}
    others_after = {key: value for key, value in pairs(after).items() if key != pair_key()}
    assert others_after == others_before


def without_seconds(data: dict[str, Any]) -> dict[str, Any]:
    rest = copy.deepcopy(data)
    entry(rest, *pair_key()).pop("seconds")
    return rest


def test_append_passes_adds_one_time_and_changes_nothing_else(
    quick: dict[str, Any], tmp_path: Path
) -> None:
    target = copy_of_quick(quick, tmp_path)
    data = read_json(target)
    data["commit"] = "0" * 40
    target.write_text(json.dumps(data), encoding="utf-8")
    old_passes = entry(data, *pair_key())["seconds"]["passes"]

    result = bench(
        "run",
        "--scenario",
        "home-small-strict",
        "--engine",
        "baseline",
        "--passes",
        "1",
        "--append-passes",
        "--work-dir",
        new_dir(tmp_path / "work"),
        "--out",
        target,
    )
    succeeded(result)
    after = read_json(target)
    seconds = entry(after, *pair_key())["seconds"]
    assert len(seconds["passes"]) == len(old_passes) + 1, seconds
    assert seconds["passes"][: len(old_passes)] == old_passes, seconds
    assert seconds["median"] == pytest.approx(statistics.median(seconds["passes"]))
    assert after["commit"] == "0" * 40
    assert without_seconds(after) == without_seconds(data)


def tamper_fingerprint(value: dict[str, Any]) -> None:
    value["fingerprint"] = "f" * 64 if value["fingerprint"] != "f" * 64 else "e" * 64


def tamper_quality(value: dict[str, Any]) -> None:
    value["quality"]["planned"] += 1000


def tamper_proof(value: dict[str, Any]) -> None:
    value["proof"]["kind"] = value["proof"]["kind"] + "-other"


@pytest.mark.parametrize("tamper", [tamper_fingerprint, tamper_quality, tamper_proof])
def test_append_passes_refuses_a_different_measure_and_keeps_the_bytes(
    quick: dict[str, Any], tmp_path: Path, tamper: Any
) -> None:
    target = copy_of_quick(quick, tmp_path)
    data = read_json(target)
    tamper(entry(data, *pair_key()))
    target.write_text(json.dumps(data), encoding="utf-8")
    kept = target.read_bytes()
    work = new_dir(tmp_path / "work")

    result = bench(
        "run",
        "--scenario",
        "home-small-strict",
        "--engine",
        "baseline",
        "--passes",
        "1",
        "--append-passes",
        "--work-dir",
        work,
        "--out",
        target,
    )
    assert result.returncode == 1, (result.returncode, result.stdout, result.stderr)
    assert target.read_bytes() == kept
    # The call ended in error: its work folder stays in place.
    assert len(subfolders(work)) == 1


def test_append_passes_creates_the_missing_file_then_appends(tmp_path: Path) -> None:
    target = tmp_path / "absent" / "measure.json"
    target.parent.mkdir()
    work = new_dir(tmp_path / "work")
    counts = []
    for _ in range(3):
        result = bench(
            "run",
            "--scenario",
            "home-small-strict",
            "--engine",
            "baseline",
            "--passes",
            "1",
            "--append-passes",
            "--work-dir",
            work,
            "--out",
            target,
        )
        succeeded(result)
        data = read_json(target)
        assert data.get("format") == FORMAT
        value = entry(data, *pair_key())
        check_ok_entry(value)
        counts.append(len(value["seconds"]["passes"]))
    assert counts == [1, 2, 3]


def test_append_passes_creates_a_pair_missing_from_the_file(
    quick: dict[str, Any], tmp_path: Path
) -> None:
    target = copy_of_quick(quick, tmp_path)
    data = read_json(target)
    result = bench(
        "run",
        "--scenario",
        "home-small-progress",
        "--engine",
        "baseline",
        "--passes",
        "1",
        "--append-passes",
        "--work-dir",
        new_dir(tmp_path / "work"),
        "--out",
        target,
    )
    succeeded(result)
    after = read_json(target)
    created = entry(after, "home-small-progress", "baseline")
    check_ok_entry(created)
    assert len(created["seconds"]["passes"]) == 1
    for key, value in pairs(data).items():
        assert entry(after, *key) == value, key


# --------------------------------------------------------------------------- work folders


def test_run_adds_one_work_folder_and_keeps_what_was_there(quick: dict[str, Any]) -> None:
    work: Path = quick["work"]
    before = quick["before"]
    after = subfolders(work)
    assert before["folders"] < after
    assert len(after - before["folders"]) == 1
    kept = tree(work)
    for name, content in before["tree"].items():
        assert kept.get(name) == content, name


def test_run_help_names_the_default_work_folder() -> None:
    result = bench("run", "--help")
    assert "data/bench/tmp" in result.stdout + result.stderr, result.stdout + result.stderr


# --------------------------------------------------------------------------- metrics


NOW = 1_000_000


def assignment(task_id: str, lane: str, start: int, end: int) -> dict[str, Any]:
    return {"task_id": task_id, "lane": lane, "start": start, "end": end, "status": "planned"}


def test_idle_counts_capacity_until_the_last_end_minus_busy_time() -> None:
    plan = [
        assignment("a", "builder", NOW, NOW + 3600),
        assignment("b", "builder", NOW + 600, NOW + 4200),
        assignment("c", "builder", NOW + 4200, NOW + 5000),
        assignment("d", "lab", NOW + 1000, NOW + 2000),
    ]
    lanes = {"builder": 2, "lab": 1}
    kept = copy.deepcopy((plan, lanes))
    # builder: 2 x 5000 - (3600 + 3600 + 800); lab: 1 x 2000 - 1000.
    assert metrics().idle_s(plan, lanes, NOW) == {"builder": 2000, "lab": 1000}
    assert metrics().idle_s(plan, lanes, NOW) == {"builder": 2000, "lab": 1000}
    assert (plan, lanes) == kept


def test_sleep_ends_counts_the_ends_inside_a_sleep_window() -> None:
    plan = [
        assignment("a", "builder", NOW, NOW + 3600),
        assignment("b", "builder", NOW + 600, NOW + 4200),
        assignment("c", "builder", NOW + 4200, NOW + 5000),
        assignment("d", "lab", NOW + 1000, NOW + 2000),
        assignment("e", "lab", NOW + 2000, NOW + 25_000),
    ]
    windows = [(NOW + 3000, NOW + 4500), (NOW + 20_000, NOW + 30_000)]
    kept = copy.deepcopy((plan, windows))
    assert metrics().sleep_ends(plan, windows) == 3
    assert metrics().sleep_ends(plan, windows) == 3
    assert (plan, windows) == kept


def test_logins_per_day_groups_starts_within_900_seconds() -> None:
    plan = [
        assignment("a", "builder", 0, 5000),
        assignment("b", "builder", 0, 6000),
        assignment("c", "lab", 100, 7000),
        assignment("d", "builder", 9000, 12_000),
        assignment("e", "builder", 9300, 12_000),
        assignment("f", "lab", 36_000, 40_000),
    ]
    kept = copy.deepcopy(plan)
    # Three distinct login instants over two days.
    assert metrics().logins_per_day(plan, 2) == pytest.approx(1.5)
    assert metrics().logins_per_day(plan, 2) == pytest.approx(1.5)
    assert plan == kept


def test_goal_finish_is_the_aimed_town_hall_end_or_the_last_end() -> None:
    plan = [
        assignment("9000001:0:5", "builder", 0, 50_000),
        assignment("9000004:0:2", "builder", 50_000, 70_000),
        assignment("9000007:0:3", "lab", 1000, 60_000),
    ]
    kept = copy.deepcopy(plan)
    assert metrics().goal_finish_s(plan, "9000001:0:5") == 50_000
    assert metrics().goal_finish_s(plan, None) == 70_000
    assert plan == kept


# --------------------------------------------------------------------------- maintainability

ALPHA = """# header comment

import os


def alpha(x):
    # inner comment
    if x and os.sep:
        return 1
    return 0


def beta(items):
    total = 0
    for item in items:
        if item:
            total += item

    while total > 10:
        total -= 10
    return total
"""

GAMMA = """def gamma(values):
    try:
        return [v * 2 for v in values]
    except TypeError:
        return []
"""


def test_maintainability_counts_two_known_files(tmp_path: Path) -> None:
    root = tmp_path / "code"
    root.mkdir()
    (root / "alpha.py").write_bytes(ALPHA.encode("utf-8"))
    (root / "gamma.py").write_bytes(GAMMA.encode("utf-8"))
    out = tmp_path / "size.json"
    succeeded(bench("maintainability", "--root", root, "--out", out))
    size = read_json(out)
    # alpha: 1 + if + and = 3; beta: 1 + for + if + while = 4; gamma: 1 + except + comprehension.
    assert {key: size.get(key) for key in SIZE_KEYS} == {
        "files": 2,
        "loc": 18,
        "functions": 3,
        "complexity_sum": 10,
        "complexity_max": 4,
    }


# --------------------------------------------------------------------------- local


def put_scenario_village(data_dir: Path, scenario_id: str) -> str:
    """A ClashPilot database holding the scenario's pack, export, manual input and schedule."""
    clock = scenario_doc(scenario_id)["clock"]
    pack = scenario_doc(scenario_id, "pack.json")
    settings = Settings(data_dir=data_dir, frontend_dist=data_dir / "no-dist")
    client = TestClient(create_app(settings, clock=lambda: clock))
    assert client.post("/api/gamedata/packs", json=pack).status_code in (200, 201)
    response = client.put(f"/api/gamedata/packs/{pack['pack_id']}/active")
    assert response.status_code == 200, response.text
    response = client.post(
        "/api/villages/import",
        content=json.dumps(scenario_doc(scenario_id, "export.json")).encode("utf-8"),
        headers={"content-type": "application/json"},
    )
    assert response.status_code in (200, 201), response.text
    village_id = str(response.json()["village_id"])
    manual = scenario_doc(scenario_id, "manual.json")
    response = client.put(f"/api/villages/{village_id}/manual", json=manual)
    assert response.status_code == 200, response.text
    schedule = scenario_doc(scenario_id, "schedule.json")
    response = client.put(f"/api/villages/{village_id}/schedule", json=schedule)
    assert response.status_code == 200, response.text
    return village_id


def test_local_measures_a_copy_and_leaves_the_database_untouched(tmp_path: Path) -> None:
    data_dir = tmp_path / "base"
    data_dir.mkdir()
    village_id = put_scenario_village(data_dir, "home-small-strict")
    assert (data_dir / "clashpilot.db").is_file()
    work = new_dir(tmp_path / "work")
    out = tmp_path / "local.json"
    data_before = tree(data_dir)
    outside_before = tree(tmp_path, skip=work)

    result = bench(
        "local",
        "--data-dir",
        data_dir,
        "--engine",
        "baseline",
        "--work-dir",
        work,
        "--out",
        out,
    )
    succeeded(result)
    assert tree(data_dir) == data_before
    created = subfolders(work)
    assert len(created) == 1, created
    copies = list((work / created.pop()).rglob("clashpilot.db"))
    assert copies, "the working copy of the database is not in the work folder"
    outside_after = tree(tmp_path, skip=work)
    assert set(outside_after) - set(outside_before) == {"local.json"}
    assert {name: outside_after[name] for name in outside_before} == outside_before
    assert village_id in out.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- before.json


def before() -> dict[str, Any]:
    data = read_json(BEFORE)
    assert isinstance(data, dict)
    return data


def known_commit(sha: str) -> bool:
    result = subprocess.run(
        ["git", "cat-file", "-e", f"{sha}^{{commit}}"],
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def test_before_measure_covers_ten_scenarios_and_four_engines() -> None:
    data = before()
    assert data.get("format") == FORMAT
    commit = data.get("commit")
    assert isinstance(commit, str) and COMMIT.fullmatch(commit), commit
    assert known_commit(commit), f"commit {commit} is not in the repository"
    assert set(data["scenarios"]) == set(SCENARIO_IDS)
    for scenario_id in SCENARIO_IDS:
        scenario = data["scenarios"][scenario_id]
        assert scenario.get("tasks") == scenario_doc(scenario_id)["tasks"], scenario_id
        assert set(scenario["engines"]) == set(ENGINES), scenario_id
        expected = fingerprint(SCENARIOS / scenario_id)
        lanes = set(scenario_doc(scenario_id)["lanes"])
        for engine in ENGINES:
            value = entry(data, scenario_id, engine)
            assert value.get("status") in ("ok", "error"), (scenario_id, engine, value)
            if value["status"] == "ok":
                check_ok_entry(value, lanes)
            else:
                message = value.get("message")
                assert isinstance(message, str) and message.strip(), (scenario_id, engine)
            if "fingerprint" in value:
                assert value["fingerprint"] == expected, (scenario_id, engine)


def test_before_measure_holds_the_tracked_variant_and_maintainability() -> None:
    data = before()
    tracked = data.get("informational", {}).get("tracked")
    assert isinstance(tracked, dict), "informational.tracked is missing"
    for scenario_id in ("home-small-strict", "home-medium-th-strict"):
        engines = tracked["scenarios"][scenario_id]["engines"]
        assert isinstance(engines, dict) and engines, scenario_id
        for engine, value in engines.items():
            assert value.get("status") in ("ok", "error"), (scenario_id, engine, value)

    size = data.get("maintainability")
    assert isinstance(size, dict), "maintainability is missing"
    for part in ("engine", "backend"):
        assert all(is_int(size[part].get(key)) for key in SIZE_KEYS), (part, size[part])
        assert size[part]["files"] > 0 and size[part]["functions"] > 0, part
    assert all(is_int(size["frontend"].get(key)) for key in ("files", "loc")), size["frontend"]
    test_keys = ("backend_files", "backend_tests", "frontend_files")
    assert all(is_int(size["tests"].get(key)) for key in test_keys), size["tests"]
    assert "verify_seconds" in size
    assert size["verify_seconds"] is None or is_number(size["verify_seconds"])


# --------------------------------------------------------------------------- summary


def pair_lines(output: str, scenario_id: str, engine: str) -> list[str]:
    lines = []
    for line in output.splitlines():
        tokens = set(re.split(r"[\s|,;]+", line))
        if scenario_id in tokens and engine in tokens:
            lines.append(line)
    return lines


def test_summary_prints_one_line_per_pair_of_the_before_measure() -> None:
    data = before()
    result = bench("summary", BEFORE)
    succeeded(result)
    for scenario_id, engine in pairs(data):
        found = pair_lines(result.stdout, scenario_id, engine)
        assert len(found) == 1, (scenario_id, engine, found)


def test_summary_line_holds_the_values_of_its_pair(tmp_path: Path) -> None:
    measure = {
        "format": FORMAT,
        "commit": "0" * 40,
        "scenarios": {
            "home-small-strict": {
                "tasks": 12,
                "engines": {
                    "rollout": {
                        "status": "ok",
                        "fingerprint": "a" * 64,
                        "quality": {
                            "planned": 12,
                            "goal_finish_s": 123_456,
                            "idle_s": {"builder": 700, "lab": 50},
                            "sleep_ends": 4,
                            "logins_per_day": 2.0,
                        },
                        "proof": {"kind": "heuristic", "bound": None, "gap": None},
                        "score": 0.5,
                        "seconds": {"median": 9.0, "passes": [9.0]},
                    }
                },
            }
        },
    }
    path = tmp_path / "measure.json"
    path.write_text(json.dumps(measure), encoding="utf-8")
    result = bench("summary", path)
    succeeded(result)
    found = pair_lines(result.stdout, "home-small-strict", "rollout")
    assert len(found) == 1, result.stdout
    line = found[0]
    numbers = {float(text) for text in NUMBER.findall(line)}
    # goal_finish_s, idle sum, sleep_ends, logins_per_day, seconds.median.
    for value in (123_456, 750, 4, 2, 9):
        assert float(value) in numbers, (value, line)
    assert "heuristic" in line
