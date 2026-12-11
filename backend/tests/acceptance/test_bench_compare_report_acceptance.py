"""Acceptance tests for T02: `compare`, `report` and `experiments` of the planning bench.

SPEC section 4.6 and ADR-T4.

Frozen with the task. They drive the bench through its command line, `node scripts/bench.mjs
<command>` from the repository root. Measure files are small hand-written JSON files in the
`planbench/1` format of T01 (pytest stops a test at 20 s); the only test that measures anything is
the one of `compare --quick`, and it passes `--work-dir` inside the pytest temp folder, so the
verification never fills `data/bench/tmp/`. Every `report` call passes `--explanations` (a file or
a path that does not exist), so a later `docs/bench/explanations.json` cannot change these tests.

Shapes that the task text leaves open are fixed here:

- `compare <before> <after> --json` prints one JSON object holding at least `improved`,
  `degraded`, `unchanged`, `not_comparable`, `missing` (lists) and `verdict`. Each item of
  `improved` and `degraded` is an object with `scenario`, `engine`, `metric`, `before`, `after`
  (the two raw values of the measure files). Metric names: `planned`, `goal_finish_s`,
  `idle_s.<lane>`, `sleep_ends`, `logins_per_day`, `proof.kind`, `proof.gap`, `seconds.median`.
  The items of `unchanged`, `not_comparable` and `missing` have no fixed shape: the tests only read
  whether their text mentions a scenario id (and an engine name). A metric that is neither better
  nor worse is read as "in neither `improved` nor `degraded`". An `error` entry on one side gives
  one item of `improved` or `degraded` for the pair (its `metric` and values are not read).
- `report` prints nothing the tests read; it writes the file of `--out`. A section is a Markdown
  heading (any level) whose title starts with the section name; its body runs to the next heading
  of the same or a higher level. In «Régressions», each regression is listed on one line holding
  the scenario id, the engine, the metric and the two values (a `degraded` element of the
  comparison; a maintainability measure larger after than before: the line holds the measure key,
  e.g. `complexity_max`, and the two values). The explanation of a regression is written on the
  lines that follow its line and before the line of the next regression. Values of the tests are
  integers below 1000, so no number format matters.
- An experiment is `<dir>/<id>.json` with the eleven keys of the task (`changes` and
  `pinned_changes` are lists of strings, `title`, `hypothesis` and `notes` strings, `kept` a
  boolean); `baseline` and `candidate` are file names relative to `<dir>/<id>/`, here
  `baseline.json` and `candidate.json`, both measure files. `experiments --dir` prints one line per
  experiment holding its id, its theme, its verdict and `gardée` or `abandonnée`.

The helpers that decide something are checked on what exists already: `bench summary` (T01) reads
the hand-written measure files, and the section reader reads a hand-written report.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
BACKEND = ROOT / "backend"
BENCH = ROOT / "scripts" / "bench.mjs"
SCENARIOS = BACKEND / "planbench" / "scenarios"
BENCH_TMP = ROOT / "data" / "bench" / "tmp"

FORMAT = "planbench/1"
SID = "home-small-strict"
OTHER = "builder-small-strict"
THIRD = "home-medium-th-strict"
FINGERPRINT = "a" * 64
RESULT_KEYS = ("improved", "degraded", "unchanged", "not_comparable", "missing", "verdict")
ITEM_KEYS = ("scenario", "engine", "metric", "before", "after")
SECTIONS = (
    "Résumé",
    "Performance",
    "Qualité de planification",
    "Maintenabilité",
    "Régressions",
    "Expériences gardées",
    "Expériences abandonnées",
    "Mode suivi (information)",
)
EXPERIMENT_KEYS = (
    "id",
    "theme",
    "title",
    "hypothesis",
    "changes",
    "baseline",
    "candidate",
    "verdict",
    "kept",
    "pinned_changes",
    "notes",
)
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")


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


def succeeded(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode == 0, described(result)


def output(result: subprocess.CompletedProcess[str]) -> str:
    return result.stdout + result.stderr


# --------------------------------------------------------------------------- measure files


def make_entry(
    *,
    planned: int = 24,
    goal: int | None = 1000,
    idle_builder: int = 100,
    idle_lab: int = 200,
    sleep: int = 2,
    logins: float = 4.0,
    kind: str = "feasible",
    gap: float | None = 10.0,
    median: float = 1.0,
    passes: list[float] | None = None,
    fingerprint: str = FINGERPRINT,
) -> dict[str, Any]:
    return {
        "status": "ok",
        "fingerprint": fingerprint,
        "quality": {
            "planned": planned,
            "goal_finish_s": goal,
            "idle_s": {"builder": idle_builder, "lab": idle_lab},
            "sleep_ends": sleep,
            "logins_per_day": logins,
        },
        "proof": {"kind": kind, "bound": 5.0, "gap": gap},
        "score": 0.5,
        "seconds": {"median": median, "passes": passes if passes is not None else [median]},
    }


def error_entry(fingerprint: str = FINGERPRINT) -> dict[str, Any]:
    return {"status": "error", "fingerprint": fingerprint, "message": "boom"}


def maintainability(**engine: int) -> dict[str, Any]:
    return {
        "engine": {
            "files": 26,
            "loc": 650,
            "functions": 336,
            "complexity_sum": 818,
            "complexity_max": 34,
            **engine,
        },
        "backend": {
            "files": 66,
            "loc": 860,
            "functions": 590,
            "complexity_sum": 636,
            "complexity_max": 34,
        },
        "frontend": {"files": 80, "loc": 528},
        "tests": {"backend_files": 81, "backend_tests": 1001, "frontend_files": 20},
        "verify_seconds": 99.6,
    }


def measure_file(
    path: Path,
    scenarios: dict[str, dict[str, dict[str, Any]]],
    *,
    size: dict[str, Any] | None = None,
    tracked: dict[str, dict[str, dict[str, Any]]] | None = None,
) -> Path:
    """A measure file of the `planbench/1` format: {scenario: {engine: entry}} written to path."""

    def section(content: dict[str, dict[str, dict[str, Any]]]) -> dict[str, Any]:
        return {sid: {"tasks": 5, "engines": engines} for sid, engines in content.items()}

    data: dict[str, Any] = {"format": FORMAT, "commit": "abc1234", "scenarios": section(scenarios)}
    if tracked is not None:
        data["informational"] = {"tracked": {"scenarios": section(tracked)}}
    data["maintainability"] = size if size is not None else maintainability()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    return path


def pair_files(
    folder: Path,
    before: dict[str, dict[str, dict[str, Any]]],
    after: dict[str, dict[str, dict[str, Any]]],
) -> tuple[Path, Path]:
    return (
        measure_file(folder / "before.json", before),
        measure_file(folder / "after.json", after),
    )


def compare(before: Path, after: Path) -> dict[str, Any]:
    result = bench("compare", before, after, "--json")
    try:
        data = json.loads(result.stdout)
    except ValueError:
        pytest.fail(f"`compare --json` did not print one JSON object\n{described(result)}")
    assert isinstance(data, dict), described(result)
    for key in RESULT_KEYS:
        assert key in data, f"`{key}` is missing from {sorted(data)}"
    for key in RESULT_KEYS[:5]:
        assert isinstance(data[key], list), (key, data[key])
    assert data["verdict"] in ("keep", "abandon"), data["verdict"]
    return data


def compared(
    folder: Path,
    before: dict[str, dict[str, dict[str, Any]]],
    after: dict[str, dict[str, dict[str, Any]]],
) -> dict[str, Any]:
    return compare(*pair_files(folder, before, after))


def one(sid: str = SID, engine: str = "rollout", **entry: Any) -> dict[str, dict[str, Any]]:
    return {sid: {engine: make_entry(**entry)}}


def items(data: dict[str, Any], bucket: str, scenario: str, engine: str) -> list[dict[str, Any]]:
    return [
        item
        for item in data[bucket]
        if isinstance(item, dict)
        and item.get("scenario") == scenario
        and item.get("engine") == engine
    ]


def mentions(data: dict[str, Any], bucket: str, *names: str) -> bool:
    text = json.dumps(data[bucket], ensure_ascii=False)
    return all(name in text for name in names)


# --------------------------------------------------------------------------- reports


def sections(markdown: str) -> dict[str, list[str]]:
    lines = markdown.splitlines()
    found: dict[str, list[str]] = {}
    for index, line in enumerate(lines):
        heading = HEADING.match(line)
        if heading is None:
            continue
        level = len(heading.group(1))
        body: list[str] = []
        for follow in lines[index + 1 :]:
            deeper = HEADING.match(follow)
            if deeper is not None and len(deeper.group(1)) <= level:
                break
            body.append(follow)
        found[heading.group(2)] = body
    return found


def section(markdown: str, name: str) -> list[str]:
    found = [body for title, body in sections(markdown).items() if title.startswith(name)]
    assert found, f"no section «{name}»; headings: {list(sections(markdown))}"
    return found[0]


def report_args(
    folder: Path,
    before: Path,
    after: Path,
    *,
    explanations: list[dict[str, str]] | None = None,
    name: str = "RAPPORT.md",
) -> list[str | Path]:
    experiments = folder / "experiments"
    experiments.mkdir(parents=True, exist_ok=True)
    notes = folder / "explanations.json"
    if explanations is not None:
        notes.write_text(json.dumps(explanations, ensure_ascii=False), encoding="utf-8")
    return [
        "--before",
        before,
        "--after",
        after,
        "--experiments",
        experiments,
        "--out",
        folder / name,
        "--explanations",
        notes,
    ]


def written_report(
    folder: Path,
    before: dict[str, dict[str, dict[str, Any]]],
    after: dict[str, dict[str, dict[str, Any]]],
    *,
    before_size: dict[str, Any] | None = None,
    after_size: dict[str, Any] | None = None,
    explanations: list[dict[str, str]] | None = None,
) -> str:
    before_file = measure_file(folder / "before.json", before, size=before_size)
    after_file = measure_file(folder / "after.json", after, size=after_size)
    result = bench(
        "report", *report_args(folder, before_file, after_file, explanations=explanations)
    )
    succeeded(result)
    out = folder / "RAPPORT.md"
    assert out.is_file(), "report wrote no file at --out"
    return out.read_text(encoding="utf-8")


def regression_pairs() -> tuple[dict[str, Any], dict[str, Any]]:
    """Two degraded measures (goal_finish_s, sleep_ends), one improved one, one equal pair."""
    before = {
        SID: {"rollout": make_entry(goal=412), "baseline": make_entry()},
        OTHER: {"baseline": make_entry(sleep=13)},
        THIRD: {"auto": make_entry(goal=733)},
    }
    after = {
        SID: {"rollout": make_entry(goal=587), "baseline": make_entry()},
        OTHER: {"baseline": make_entry(sleep=58)},
        THIRD: {"auto": make_entry(goal=611)},
    }
    return before, after


def line_of(lines: list[str], *names: str) -> int:
    hits = [index for index, line in enumerate(lines) if all(name in line for name in names)]
    assert hits, f"no line holding {names} in:\n" + "\n".join(lines)
    return hits[0]


# --------------------------------------------------------------------------- experiments


def timed(first: int, second: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """A baseline of `first` passes of 1 s and a candidate of `second` passes of 0.4 s."""
    base = one(median=1.0, passes=[1.0] * first)
    cand = one(median=0.4, passes=[0.4] * second)
    return base, cand


def quality_better() -> tuple[dict[str, Any], dict[str, Any]]:
    return one(goal=1000), one(goal=900)


def quality_worse() -> tuple[dict[str, Any], dict[str, Any]]:
    return one(goal=1000), one(goal=1100)


def write_experiment(
    folder: Path,
    exp_id: str,
    pair: tuple[dict[str, Any], dict[str, Any]],
    *,
    theme: str = "solver",
    verdict: str = "keep",
    kept: bool = False,
    drop: tuple[str, ...] = (),
    **override: Any,
) -> Path:
    """`<folder>/<id>.json` and its two measures under `<folder>/<id>/`."""
    measure_file(folder / exp_id / "baseline.json", pair[0])
    measure_file(folder / exp_id / "candidate.json", pair[1])
    doc: dict[str, Any] = {
        "id": exp_id,
        "theme": theme,
        "title": "A title",
        "hypothesis": "A hypothesis",
        "changes": ["a change"],
        "baseline": "baseline.json",
        "candidate": "candidate.json",
        "verdict": verdict,
        "kept": kept,
        "pinned_changes": [],
        "notes": "Some notes",
        **override,
    }
    for key in drop:
        del doc[key]
    path = folder / f"{exp_id}.json"
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def checked(folder: Path) -> subprocess.CompletedProcess[str]:
    return bench("experiments", "--check", "--dir", folder)


def accepted(folder: Path) -> None:
    result = checked(folder)
    assert result.returncode == 0, described(result)


def refused(folder: Path, exp_id: str) -> None:
    result = checked(folder)
    assert result.returncode == 1, described(result)
    assert f"{exp_id}.json" in output(result), described(result)


# --------------------------------------------------------------------------- witnesses


def test_hand_written_measure_files_are_read_by_the_existing_summary(tmp_path: Path) -> None:
    file = measure_file(tmp_path / "m.json", {SID: {"rollout": make_entry(), "auto": make_entry()}})
    result = bench("summary", file)
    succeeded(result)
    lines = result.stdout.splitlines()
    for engine in ("rollout", "auto"):
        assert any(SID in line.split() and engine in line.split() for line in lines), lines


def test_the_section_reader_reads_a_hand_written_report() -> None:
    text = "# Rapport\n\n## Résumé\nun\n\n## Régressions (2)\n### Détail\ndeux\n\n## Fin\ntrois\n"
    assert section(text, "Résumé") == ["un", ""]
    assert section(text, "Régressions") == ["### Détail", "deux", ""]
    assert line_of(section(text, "Régressions"), "deux") == 1


# --------------------------------------------------------------------------- compare: result

DIRECTIONS = [
    # metric, field, before, after, expected
    ("goal_finish_s", "goal", 1000, 999, "improved"),
    ("goal_finish_s", "goal", 1000, 1001, "degraded"),
    ("idle_s.builder", "idle_builder", 100, 50, "improved"),
    ("idle_s.builder", "idle_builder", 100, 150, "degraded"),
    ("idle_s.lab", "idle_lab", 200, 100, "improved"),
    ("idle_s.lab", "idle_lab", 200, 300, "degraded"),
    ("sleep_ends", "sleep", 2, 1, "improved"),
    ("sleep_ends", "sleep", 1, 2, "degraded"),
    ("logins_per_day", "logins", 4.0, 3.99, "improved"),
    ("logins_per_day", "logins", 4.0, 4.01, "degraded"),
    ("logins_per_day", "logins", 4.0, 3.0, "improved"),
    ("proof.gap", "gap", 10.0, 5.0, "improved"),
    ("proof.gap", "gap", 5.0, 10.0, "degraded"),
    ("planned", "planned", 24, 25, "improved"),
    ("planned", "planned", 25, 24, "degraded"),
    ("proof.kind", "kind", "heuristic", "feasible", "improved"),
    ("proof.kind", "kind", "feasible", "optimal_window", "improved"),
    ("proof.kind", "kind", "heuristic", "optimal_window", "improved"),
    ("proof.kind", "kind", "feasible", "heuristic", "degraded"),
    ("proof.kind", "kind", "optimal_window", "feasible", "degraded"),
    ("proof.kind", "kind", "optimal_window", "heuristic", "degraded"),
    ("seconds.median", "median", 1.0, 0.5, "improved"),
    ("seconds.median", "median", 1.0, 0.25, "improved"),
    ("seconds.median", "median", 1.0, 2.0, "degraded"),
    ("seconds.median", "median", 1.0, 4.0, "degraded"),
]
UNCHANGED = [
    ("logins_per_day", "logins", 4.0, 4.0004),
    ("logins_per_day", "logins", 4.0, 3.9996),
    ("seconds.median", "median", 1.0, 0.51),
    ("seconds.median", "median", 1.0, 0.75),
    ("seconds.median", "median", 1.0, 1.0),
    ("seconds.median", "median", 1.0, 1.5),
    ("seconds.median", "median", 1.0, 1.99),
    ("goal_finish_s", "goal", 1000, 1000),
]


@pytest.mark.parametrize(
    ("metric", "field", "before", "after", "expected"),
    DIRECTIONS,
    ids=[f"{row[0]}:{row[2]}->{row[3]}" for row in DIRECTIONS],
)
def test_each_measure_is_classified_in_its_direction(
    tmp_path: Path, metric: str, field: str, before: Any, after: Any, expected: str
) -> None:
    data = compared(tmp_path, one(**{field: before}), one(**{field: after}))
    other = "degraded" if expected == "improved" else "improved"
    found = [item for item in data[expected] if item.get("metric") == metric]
    assert len(found) == 1, (metric, data)
    item = found[0]
    assert item["scenario"] == SID and item["engine"] == "rollout", item
    assert item["before"] == before and item["after"] == after, item
    assert [item for item in data[other] if item.get("metric") == metric] == [], data
    assert data["verdict"] == ("keep" if expected == "improved" else "abandon"), data


@pytest.mark.parametrize(
    ("metric", "field", "before", "after"),
    UNCHANGED,
    ids=[f"{row[0]}:{row[2]}->{row[3]}" for row in UNCHANGED],
)
def test_a_measure_inside_its_tolerance_is_in_neither_improved_nor_degraded(
    tmp_path: Path, metric: str, field: str, before: Any, after: Any
) -> None:
    data = compared(tmp_path, one(**{field: before}), one(**{field: after}))
    assert data["improved"] == [] and data["degraded"] == [], (metric, data)
    assert data["verdict"] == "abandon"


def test_every_listed_item_carries_scenario_engine_metric_before_and_after(tmp_path: Path) -> None:
    before = {SID: {"rollout": make_entry(goal=1000, sleep=2, planned=24)}}
    after = {SID: {"rollout": make_entry(goal=900, sleep=5, planned=30)}}
    data = compared(tmp_path, before, after)
    assert {item["metric"] for item in data["improved"]} == {"goal_finish_s", "planned"}
    assert {item["metric"] for item in data["degraded"]} == {"sleep_ends"}
    for item in [*data["improved"], *data["degraded"]]:
        for key in ITEM_KEYS:
            assert key in item, (key, item)
        assert item["scenario"] == SID and item["engine"] == "rollout"


def test_identical_files_leave_everything_unchanged_and_abandon(tmp_path: Path) -> None:
    pair = {SID: {"rollout": make_entry(), "baseline": make_entry()}}
    data = compared(tmp_path, pair, pair)
    assert data["improved"] == [] and data["degraded"] == []
    assert data["not_comparable"] == [] and data["missing"] == []
    assert data["unchanged"], data
    assert data["verdict"] == "abandon"


# --------------------------------------------------------------------------- compare: verdict


def test_verdict_is_keep_when_something_improved_and_nothing_degraded(tmp_path: Path) -> None:
    before = {SID: {"rollout": make_entry(goal=1000), "baseline": make_entry()}}
    after = {SID: {"rollout": make_entry(goal=900), "baseline": make_entry()}}
    data = compared(tmp_path, before, after)
    assert len(data["improved"]) == 1 and data["degraded"] == []
    assert data["verdict"] == "keep"


def test_verdict_is_abandon_when_one_measure_degraded_next_to_an_improved_one(
    tmp_path: Path,
) -> None:
    before = {SID: {"rollout": make_entry(goal=1000)}, OTHER: {"rollout": make_entry(sleep=2)}}
    after = {SID: {"rollout": make_entry(goal=900)}, OTHER: {"rollout": make_entry(sleep=3)}}
    data = compared(tmp_path, before, after)
    assert [item["scenario"] for item in data["improved"]] == [SID]
    assert [item["scenario"] for item in data["degraded"]] == [OTHER]
    assert data["verdict"] == "abandon"


def test_a_degraded_measure_alone_gives_abandon(tmp_path: Path) -> None:
    data = compared(tmp_path, one(sleep=2), one(sleep=3))
    assert data["improved"] == [] and len(data["degraded"]) == 1
    assert data["verdict"] == "abandon"


# --------------------------------------------------------------------------- compare: scenarios


def test_a_scenario_with_another_fingerprint_is_not_comparable_and_out_of_the_verdict(
    tmp_path: Path,
) -> None:
    other = "b" * 64
    before = {
        SID: {"rollout": make_entry(goal=1000)},
        OTHER: {"rollout": make_entry(goal=1000, sleep=2)},
    }
    after = {
        SID: {"rollout": make_entry(goal=900)},
        OTHER: {"rollout": make_entry(goal=2000, sleep=9, fingerprint=other)},
    }
    data = compared(tmp_path, before, after)
    assert mentions(data, "not_comparable", OTHER), data
    assert not mentions(data, "not_comparable", SID), data
    assert items(data, "degraded", OTHER, "rollout") == []
    assert [item["scenario"] for item in data["improved"]] == [SID]
    assert data["verdict"] == "keep"


def test_an_improvement_on_a_scenario_with_another_fingerprint_is_not_counted(
    tmp_path: Path,
) -> None:
    before = one(goal=1000)
    after = one(goal=900, fingerprint="b" * 64)
    data = compared(tmp_path, before, after)
    assert mentions(data, "not_comparable", SID), data
    assert data["improved"] == [] and data["degraded"] == []
    assert data["verdict"] == "abandon"


@pytest.mark.parametrize(
    ("before", "after", "names"),
    [
        pytest.param(
            {SID: {"rollout": make_entry()}, OTHER: {"rollout": make_entry()}},
            {SID: {"rollout": make_entry(goal=900)}},
            (OTHER,),
            id="scenario-only-before",
        ),
        pytest.param(
            {SID: {"rollout": make_entry()}},
            {SID: {"rollout": make_entry(goal=900)}, OTHER: {"rollout": make_entry()}},
            (OTHER,),
            id="scenario-only-after",
        ),
        pytest.param(
            {SID: {"rollout": make_entry(), "cpsat": make_entry()}},
            {SID: {"rollout": make_entry(goal=900)}},
            (SID, "cpsat"),
            id="engine-only-before",
        ),
        pytest.param(
            {SID: {"rollout": make_entry()}},
            {SID: {"rollout": make_entry(goal=900), "auto": make_entry()}},
            (SID, "auto"),
            id="engine-only-after",
        ),
    ],
)
def test_a_scenario_or_engine_absent_on_one_side_is_missing_and_out_of_the_verdict(
    tmp_path: Path, before: dict[str, Any], after: dict[str, Any], names: tuple[str, ...]
) -> None:
    data = compared(tmp_path, before, after)
    assert mentions(data, "missing", *names), data
    assert [item["engine"] for item in data["improved"]] == ["rollout"], data
    assert data["degraded"] == []
    assert data["verdict"] == "keep"


# --------------------------------------------------------------------------- compare: errors


def test_an_error_entry_after_only_is_degraded(tmp_path: Path) -> None:
    before = {SID: {"rollout": make_entry(), "baseline": make_entry()}}
    after = {SID: {"rollout": error_entry(), "baseline": make_entry()}}
    data = compared(tmp_path, before, after)
    found = items(data, "degraded", SID, "rollout")
    assert len(found) == 1, data
    for key in ITEM_KEYS:
        assert key in found[0], (key, found[0])
    assert items(data, "improved", SID, "rollout") == []
    assert data["verdict"] == "abandon"


def test_an_error_entry_before_only_is_improved(tmp_path: Path) -> None:
    before = {SID: {"rollout": error_entry(), "baseline": make_entry()}}
    after = {SID: {"rollout": make_entry(), "baseline": make_entry()}}
    data = compared(tmp_path, before, after)
    found = items(data, "improved", SID, "rollout")
    assert len(found) == 1, data
    for key in ITEM_KEYS:
        assert key in found[0], (key, found[0])
    assert items(data, "degraded", SID, "rollout") == []
    assert data["verdict"] == "keep"


# --------------------------------------------------------------------------- compare --quick


def test_compare_quick_measures_in_a_new_work_folder_and_leaves_everything_in_place(
    tmp_path: Path,
) -> None:
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    from planbench import scenarios

    # One pair of the quick subset, recorded with the real fingerprint of its scenario.
    entry = make_entry(fingerprint=str(scenarios.fingerprint(SCENARIOS / SID)))
    before = measure_file(tmp_path / "before.json", {SID: {"baseline": entry}})
    work = tmp_path / "work"
    (work / "earlier").mkdir(parents=True)
    (work / "earlier" / "note.txt").write_bytes(b"kept\n")
    (work / "earlier.txt").write_bytes(b"kept too\n")
    folders_before = {child.name for child in work.iterdir() if child.is_dir()}
    files_before = {
        p.relative_to(work).as_posix(): p.read_bytes() for p in work.rglob("*") if p.is_file()
    }
    before_bytes = before.read_bytes()
    default_before = sorted(p.name for p in BENCH_TMP.iterdir()) if BENCH_TMP.is_dir() else None

    result = bench("compare", before, "--quick", "--work-dir", work)

    succeeded(result)
    assert SID in result.stdout and "baseline" in result.stdout, described(result)
    assert OTHER not in result.stdout, described(result)
    folders_after = {child.name for child in work.iterdir() if child.is_dir()}
    assert folders_before < folders_after and len(folders_after) == len(folders_before) + 1
    for name, content in files_before.items():
        assert (work / name).read_bytes() == content, name
    assert before.read_bytes() == before_bytes
    default_after = sorted(p.name for p in BENCH_TMP.iterdir()) if BENCH_TMP.is_dir() else None
    assert default_after == default_before, "the default work folder was written to"


# --------------------------------------------------------------------------- report


def test_report_writes_the_eight_sections(tmp_path: Path) -> None:
    before, after = regression_pairs()
    text = written_report(tmp_path, before, after)
    titles = list(sections(text))
    for name in SECTIONS:
        assert any(title.startswith(name) for title in titles), (name, titles)


def test_the_same_inputs_give_the_same_bytes(tmp_path: Path) -> None:
    before, after = regression_pairs()
    before_file = measure_file(tmp_path / "before.json", before)
    after_file = measure_file(tmp_path / "after.json", after)
    outs = []
    for name in ("first.md", "second.md"):
        args = report_args(tmp_path, before_file, after_file, name=name)
        succeeded(bench("report", *args))
        outs.append((tmp_path / name).read_bytes())
    assert outs[0] and outs[0] == outs[1]


def test_regressions_list_each_degraded_element_with_its_values(tmp_path: Path) -> None:
    before, after = regression_pairs()
    lines = section(written_report(tmp_path, before, after), "Régressions")
    text = "\n".join(lines)
    first = lines[line_of(lines, SID, "rollout", "goal_finish_s")]
    assert "412" in first and "587" in first, first
    second = lines[line_of(lines, OTHER, "baseline", "sleep_ends")]
    assert "13" in second and "58" in second, second
    assert "733" not in text and "611" not in text, "an improved measure is listed as a regression"
    assert "Aucune" not in text


def test_regressions_say_aucune_when_there_is_none(tmp_path: Path) -> None:
    before, _ = regression_pairs()
    lines = section(written_report(tmp_path, before, before), "Régressions")
    assert "Aucune" in "\n".join(lines)


def test_a_larger_maintainability_measure_is_a_regression(tmp_path: Path) -> None:
    scenarios = {SID: {"rollout": make_entry()}}
    larger = maintainability(complexity_max=579, functions=700)
    smaller_before = maintainability(complexity_max=341, functions=812)
    lines = section(
        written_report(
            tmp_path, scenarios, scenarios, before_size=smaller_before, after_size=larger
        ),
        "Régressions",
    )
    text = "\n".join(lines)
    row = lines[line_of(lines, "complexity_max")]
    assert "341" in row and "579" in row, row
    assert "812" not in text and "700" not in text, "a smaller measure is listed as a regression"
    assert "Aucune" not in text


def test_a_regression_without_explanation_says_so_and_an_explanation_goes_under_its_line(
    tmp_path: Path,
) -> None:
    before, after = regression_pairs()
    bare = section(written_report(tmp_path / "bare", before, after), "Régressions")
    assert "Sans explication" in "\n".join(bare)
    explained = [
        {
            "scenario": SID,
            "engine": "rollout",
            "metric": "goal_finish_s",
            "explanation": "Le choix du premier ouvrier est plus tardif.",
        }
    ]
    lines = section(
        written_report(tmp_path / "some", before, after, explanations=explained), "Régressions"
    )
    first = line_of(lines, SID, "rollout", "goal_finish_s")
    second = line_of(lines, OTHER, "baseline", "sleep_ends")
    text = line_of(lines, "Le choix du premier ouvrier est plus tardif.")
    missing = line_of(lines, "Sans explication")
    assert text > first and text != second
    assert missing > second
    if second > first:
        assert text < second
        assert missing > second
    else:
        assert text > first and missing < first


def test_every_explained_regression_carries_no_missing_mention(tmp_path: Path) -> None:
    before, after = regression_pairs()
    explained = [
        {
            "scenario": SID,
            "engine": "rollout",
            "metric": "goal_finish_s",
            "explanation": "Première raison.",
        },
        {
            "scenario": OTHER,
            "engine": "baseline",
            "metric": "sleep_ends",
            "explanation": "Deuxième raison.",
        },
    ]
    lines = section(written_report(tmp_path, before, after, explanations=explained), "Régressions")
    text = "\n".join(lines)
    assert "Première raison." in text and "Deuxième raison." in text
    assert "Sans explication" not in text
    assert line_of(lines, "Première raison.") > line_of(lines, SID, "rollout", "goal_finish_s")
    assert line_of(lines, "Deuxième raison.") > line_of(lines, OTHER, "baseline", "sleep_ends")


# --------------------------------------------------------------------------- report --check


def test_report_check_compares_with_the_regenerated_report(tmp_path: Path) -> None:
    before, after = regression_pairs()
    before_file = measure_file(tmp_path / "before.json", before)
    after_file = measure_file(tmp_path / "after.json", after)
    args = report_args(tmp_path, before_file, after_file)
    out = tmp_path / "RAPPORT.md"

    absent = bench("report", "--check", *args)
    assert absent.returncode == 1, described(absent)

    succeeded(bench("report", *args))
    written = out.read_bytes()
    same = bench("report", "--check", *args)
    assert same.returncode == 0, described(same)
    assert out.read_bytes() == written, "--check must not write the report"

    out.write_bytes(written.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    crlf = bench("report", "--check", *args)
    assert crlf.returncode == 0, described(crlf)

    out.write_bytes(written + b"A line added by hand.\n")
    different = bench("report", "--check", *args)
    assert different.returncode == 1, described(different)


# --------------------------------------------------------------------------- experiments --check


def test_check_accepts_an_absent_an_empty_and_a_gitkeep_folder(tmp_path: Path) -> None:
    accepted(tmp_path / "absent")
    empty = tmp_path / "empty"
    empty.mkdir()
    accepted(empty)
    kept = tmp_path / "kept"
    kept.mkdir()
    (kept / ".gitkeep").write_bytes(b"")
    accepted(kept)


@pytest.mark.parametrize("theme", ["solver", "heuristics", "objective"])
def test_check_accepts_a_valid_experiment_of_each_theme(tmp_path: Path, theme: str) -> None:
    write_experiment(tmp_path, "t13-a", quality_better(), theme=theme, verdict="keep", kept=True)
    accepted(tmp_path)


def test_check_accepts_an_abandoned_and_a_not_kept_experiment(tmp_path: Path) -> None:
    write_experiment(tmp_path, "t13-a", quality_worse(), verdict="abandon", kept=False)
    write_experiment(tmp_path, "t14-b", quality_better(), verdict="keep", kept=False)
    accepted(tmp_path)


@pytest.mark.parametrize("key", EXPERIMENT_KEYS)
def test_check_refuses_an_experiment_without_one_of_its_keys(tmp_path: Path, key: str) -> None:
    write_experiment(tmp_path, "t13-a", quality_better(), verdict="keep", drop=(key,))
    refused(tmp_path, "t13-a")


def test_check_refuses_an_unknown_theme(tmp_path: Path) -> None:
    write_experiment(tmp_path, "t13-a", quality_better(), theme="economy")
    refused(tmp_path, "t13-a")


@pytest.mark.parametrize("name", ["baseline", "candidate"])
def test_check_refuses_a_measure_that_does_not_exist(tmp_path: Path, name: str) -> None:
    write_experiment(tmp_path, "t13-a", quality_better())
    (tmp_path / "t13-a" / f"{name}.json").unlink()
    refused(tmp_path, "t13-a")


def test_check_refuses_a_verdict_that_differs_from_the_recomputed_one(tmp_path: Path) -> None:
    write_experiment(tmp_path, "t13-a", quality_better(), verdict="abandon", kept=False)
    refused(tmp_path, "t13-a")
    other = tmp_path / "other"
    write_experiment(other, "t14-b", quality_worse(), verdict="keep", kept=False)
    refused(other, "t14-b")


def test_check_refuses_kept_true_when_the_verdict_is_abandon(tmp_path: Path) -> None:
    write_experiment(tmp_path, "t13-a", quality_worse(), verdict="abandon", kept=True)
    refused(tmp_path, "t13-a")


def test_check_names_the_invalid_file_among_valid_ones(tmp_path: Path) -> None:
    write_experiment(tmp_path, "t13-a", quality_better(), verdict="keep", kept=True)
    write_experiment(tmp_path, "t14-b", quality_worse(), verdict="abandon", kept=True)
    refused(tmp_path, "t14-b")


def test_a_time_measured_on_one_pass_does_not_keep_an_experiment(tmp_path: Path) -> None:
    write_experiment(tmp_path, "t13-a", timed(1, 1), verdict="keep", kept=True)
    refused(tmp_path, "t13-a")


def test_a_time_measured_on_one_pass_may_stay_not_kept(tmp_path: Path) -> None:
    write_experiment(tmp_path, "t13-a", timed(1, 1), verdict="keep", kept=False)
    accepted(tmp_path)


def test_a_time_measured_on_four_passes_on_both_sides_keeps_an_experiment(tmp_path: Path) -> None:
    write_experiment(tmp_path, "t13-a", timed(4, 4), verdict="keep", kept=True)
    accepted(tmp_path)


@pytest.mark.parametrize(("first", "second"), [(4, 1), (1, 4), (3, 3), (4, 3), (3, 4)])
def test_four_passes_are_needed_on_both_sides(tmp_path: Path, first: int, second: int) -> None:
    write_experiment(tmp_path, "t13-a", timed(first, second), verdict="keep", kept=True)
    refused(tmp_path, "t13-a")


def test_every_improved_time_pair_needs_its_four_passes(tmp_path: Path) -> None:
    base = {
        SID: {"rollout": make_entry(median=1.0, passes=[1.0] * 4)},
        OTHER: {"rollout": make_entry(median=1.0, passes=[1.0] * 4)},
    }
    cand = {
        SID: {"rollout": make_entry(median=0.4, passes=[0.4] * 4)},
        OTHER: {"rollout": make_entry(median=0.4, passes=[0.4])},
    }
    write_experiment(tmp_path, "t13-a", (base, cand), verdict="keep", kept=True)
    refused(tmp_path, "t13-a")


def test_a_better_quality_keeps_an_experiment_without_the_passes_condition(tmp_path: Path) -> None:
    base = one(goal=1000, median=1.0, passes=[1.0])
    cand = one(goal=900, median=0.4, passes=[0.4])
    write_experiment(tmp_path, "t13-a", (base, cand), verdict="keep", kept=True)
    accepted(tmp_path)


def test_a_better_proof_keeps_an_experiment_without_the_passes_condition(tmp_path: Path) -> None:
    base = one(kind="heuristic", median=1.0, passes=[1.0])
    cand = one(kind="feasible", median=0.4, passes=[0.4])
    write_experiment(tmp_path, "t13-a", (base, cand), verdict="keep", kept=True)
    accepted(tmp_path)


def test_the_check_does_not_assume_four_engines(tmp_path: Path) -> None:
    base = {SID: {"cpsat": make_entry(goal=1000)}}
    cand = {SID: {"cpsat": make_entry(goal=900)}}
    write_experiment(tmp_path, "t13-a", (base, cand), verdict="keep", kept=True)
    accepted(tmp_path)


# --------------------------------------------------------------------------- experiments listing


def test_experiments_prints_one_line_per_experiment(tmp_path: Path) -> None:
    write_experiment(tmp_path, "t13-a", quality_better(), theme="solver", verdict="keep", kept=True)
    write_experiment(
        tmp_path, "t14-b", quality_worse(), theme="heuristics", verdict="abandon", kept=False
    )
    result = bench("experiments", "--dir", tmp_path)
    succeeded(result)
    lines = result.stdout.splitlines()
    first = [line for line in lines if "t13-a" in line]
    second = [line for line in lines if "t14-b" in line]
    assert len(first) == 1 and len(second) == 1, lines
    assert "solver" in first[0] and "keep" in first[0] and "gardée" in first[0], first[0]
    assert "abandonnée" not in first[0], first[0]
    assert "heuristics" in second[0] and "abandon" in second[0], second[0]
    assert "abandonnée" in second[0] and "gardée" not in second[0], second[0]
