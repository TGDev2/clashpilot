"""Command line of the bench: `node scripts/bench.mjs <command>` (SPEC 4.6).

Commands: `generate`, `run`, `local`, `maintainability`, `summary`, `compare`, `report`,
`experiments`. Relative paths are read from the folder the command was launched in
(`BENCH_CALLER_CWD`, set by `scripts/bench.mjs`); the defaults of `report` and `experiments` are
read from the repository.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from planbench import (
    compare,
    experiments,
    generate,
    maintainability,
    report,
    run,
    scenarios,
)

EXPERIMENTS_DIR = "docs/bench/experiments"
BEFORE_FILE = "docs/bench/before.json"
AFTER_FILE = "docs/bench/after.json"
REPORT_FILE = "docs/bench/RAPPORT.md"
EXPLANATIONS_FILE = "docs/bench/explanations.json"

WORK_DIR_HELP = (
    "parent of the new work folder of this call (default: data/bench/tmp of the repository); "
    "the bench never deletes it"
)


def _path(raw: str) -> Path:
    path = Path(raw)
    caller = os.environ.get("BENCH_CALLER_CWD")
    return path if path.is_absolute() or not caller else Path(caller) / path


def _default(raw: str) -> Path:
    """A default path of the repository, whatever the folder the command was launched in."""
    return run.REPO / raw


def _given(raw: str | None, default: str) -> Path:
    return _path(raw) if raw else _default(default)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bench", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("generate", help="rewrite the ten scenario folders from fixed seeds")

    measure = commands.add_parser("run", help="measure scenarios through the API")
    measure.add_argument(
        "--quick",
        action="store_true",
        help="home-small-strict and builder-small-strict, baseline and rollout, one pass",
    )
    measure.add_argument(
        "--scenario",
        action="append",
        choices=scenarios.SCENARIO_IDS,
        help="scenario to measure (repeatable; default: all ten)",
    )
    measure.add_argument(
        "--engine",
        action="append",
        choices=run.ENGINES,
        help="engine to measure (repeatable; default: all four)",
    )
    measure.add_argument("--passes", type=int, default=3, help="passes per pair (default 3)")
    measure.add_argument(
        "--variant",
        choices=("on_demand", "tracked"),
        default="on_demand",
        help="tracked: the informational variant (stocks and rates)",
    )
    measure.add_argument("--out", help="measure file merged pair by pair (default: stdout)")
    measure.add_argument(
        "--append-passes",
        action="store_true",
        help="add the times of this call to the pairs already in --out",
    )
    measure.add_argument("--work-dir", help=WORK_DIR_HELP)

    local = commands.add_parser("local", help="measure each village of a ClashPilot database")
    local.add_argument("--data-dir", required=True, help="folder holding clashpilot.db")
    local.add_argument("--engine", action="append", choices=run.ENGINES)
    local.add_argument("--passes", type=int, default=1)
    local.add_argument("--out", required=True)
    local.add_argument("--work-dir", help=WORK_DIR_HELP)

    size = commands.add_parser("maintainability", help="size and complexity of the code")
    size.add_argument("--root", help="measure only the Python files under this folder")
    size.add_argument(
        "--out",
        required=True,
        help="with --root, the file written; else the measure file whose "
        "`maintainability` section is replaced",
    )
    size.add_argument(
        "--verify-seconds",
        type=float,
        default=None,
        help="duration of the session's npm run verify",
    )

    summary = commands.add_parser("summary", help="one line per scenario-engine pair")
    summary.add_argument("file")

    versus = commands.add_parser("compare", help="compare two measure files (SPEC 4.6 rule)")
    versus.add_argument("before", help="the measure taken before")
    versus.add_argument("after", nargs="?", help="the measure taken after (not with --quick)")
    versus.add_argument("--json", action="store_true", help="print the result as JSON")
    versus.add_argument(
        "--quick",
        action="store_true",
        help="measure the quick subset on the current code and compare it with <before>",
    )
    versus.add_argument("--work-dir", help=WORK_DIR_HELP)

    final = commands.add_parser("report", help="write the Markdown report of the two measures")
    final.add_argument("--before", help=f"default {BEFORE_FILE}")
    final.add_argument("--after", help=f"default {AFTER_FILE}")
    final.add_argument("--experiments", help=f"default {EXPERIMENTS_DIR}")
    final.add_argument("--out", help=f"default {REPORT_FILE}")
    final.add_argument(
        "--explanations", help=f"default {EXPLANATIONS_FILE}; absent means no explanation"
    )
    final.add_argument(
        "--check",
        action="store_true",
        help="exit 1 when the file of --out is absent or differs from the regenerated report",
    )

    listing = commands.add_parser("experiments", help="list or check the experiment files")
    listing.add_argument("--dir", help=f"default {EXPERIMENTS_DIR}")
    listing.add_argument("--check", action="store_true", help="validate the files, exit 1 if not")
    return parser


def _run(args: argparse.Namespace) -> int:
    if args.quick:
        ids = list(args.scenario or scenarios.QUICK_SCENARIOS)
        engines = list(args.engine or run.QUICK_ENGINES)
        passes = 1
    else:
        ids = list(args.scenario or scenarios.SCENARIO_IDS)
        engines = list(args.engine or run.ENGINES)
        passes = args.passes
    if passes < 1:
        print("--passes must be at least 1", file=sys.stderr)
        return 2
    work = run.new_work_dir(_path(args.work_dir) if args.work_dir else None, "run")
    print(f"work folder: {work}")
    loaded = [scenarios.load(scenario_id) for scenario_id in ids]
    results = run.measure(loaded, engines, passes, work, args.variant)
    out = _path(args.out) if args.out else None
    existing = run.read_file(out) if out is not None else None
    try:
        data = run.merge(
            existing,
            results,
            append=args.append_passes,
            variant=args.variant,
            commit=run.head_commit(),
        )
    except run.MismatchError as error:
        print(f"refused, {out} left unchanged: {error}", file=sys.stderr)
        return 1
    if out is None:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        run.write_file(out, data)
        print(f"written: {out}")
    return 0


def _local(args: argparse.Namespace) -> int:
    work = run.new_work_dir(_path(args.work_dir) if args.work_dir else None, "local")
    print(f"work folder: {work}")
    engines = list(args.engine or run.ENGINES)
    results = run.measure_local(_path(args.data_dir), engines, args.passes, work)
    data = {"format": run.FORMAT, "commit": run.head_commit(), "scenarios": results}
    out = _path(args.out)
    run.write_file(out, data)
    print(f"written: {out} ({len(results)} village bases)")
    return 0


def _maintainability(args: argparse.Namespace) -> int:
    out = _path(args.out)
    if args.root:
        root = _path(args.root)
        block: dict[str, Any] = maintainability.python_size(
            maintainability.files_under(root, (".py",))
        )
        run.write_file(out, block)
    else:
        data = run.read_file(out) or {"format": run.FORMAT}
        data["maintainability"] = maintainability.section(run.REPO, args.verify_seconds)
        run.write_file(out, data)
    print(f"written: {out}")
    return 0


def _number(value: Any, digits: int) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


def summary_lines(data: dict[str, Any]) -> list[str]:
    sections = [("", data.get("scenarios", {}))]
    tracked = data.get("informational", {}).get("tracked", {}).get("scenarios", {})
    if tracked:
        sections.append(("tracked:", tracked))
    lines = []
    for prefix, section in sections:
        for scenario_id, scenario in section.items():
            for engine, entry in scenario.get("engines", {}).items():
                name = f"{prefix}{scenario_id} {engine}"
                if entry.get("status") != "ok":
                    lines.append(f"{name} error {entry.get('message', '')}")
                    continue
                quality = entry["quality"]
                goal = quality.get("goal_finish_s")
                lines.append(
                    f"{name} ok goal_finish_s={goal if goal is not None else '-'}"
                    f" idle_s={sum(quality['idle_s'].values())}"
                    f" sleep_ends={quality['sleep_ends']}"
                    f" logins_per_day={_number(quality['logins_per_day'], 2)}"
                    f" proof={entry['proof']['kind']}"
                    f" median_s={_number(entry['seconds']['median'], 3)}"
                )
    return lines


def _summary(args: argparse.Namespace) -> int:
    data = run.read_file(_path(args.file))
    if data is None:
        print(f"{args.file} does not exist", file=sys.stderr)
        return 1
    print("\n".join(summary_lines(data)))
    return 0


def _read_measure(raw: str) -> dict[str, Any] | None:
    data = run.read_file(_path(raw))
    if data is None:
        print(f"{raw} does not exist", file=sys.stderr)
    return data


def _only_pairs(data: dict[str, Any], pairs: set[tuple[str, str]]) -> dict[str, Any]:
    """A copy of a measure file reduced to some scenario-engine pairs."""
    kept = {
        scenario_id: {
            **scenario,
            "engines": {e: v for e, v in scenario["engines"].items() if (scenario_id, e) in pairs},
        }
        for scenario_id, scenario in data["scenarios"].items()
    }
    return {**data, "scenarios": {k: v for k, v in kept.items() if v["engines"]}}


def compare_lines(result: dict[str, Any]) -> list[str]:
    lines = []
    for bucket in ("improved", "degraded"):
        for item in result[bucket]:
            lines.append(
                f"{bucket:<9} {item['scenario']} {item['engine']} {item['metric']}: "
                f"{item['before']} -> {item['after']}"
            )
    for item in result["not_comparable"]:
        lines.append(f"not_comparable {item['scenario']} {item['engine']}")
    for item in result["missing"]:
        lines.append(
            f"missing {item['scenario']} {item['engine'] or '-'} (absent {item['absent']})"
        )
    lines.append(
        f"improved {len(result['improved'])}, degraded {len(result['degraded'])}, "
        f"unchanged {len(result['unchanged'])}, not comparable {len(result['not_comparable'])}, "
        f"missing {len(result['missing'])}"
    )
    lines.append(f"verdict: {result['verdict']}")
    return lines


def _compare_quick(before: dict[str, Any], work_dir: str | None, log: Any) -> dict[str, Any] | None:
    """The quick subset of `before`, measured on the current code in a new work folder."""
    wanted = {
        (scenario_id, engine)
        for scenario_id, scenario in before.get("scenarios", {}).items()
        for engine in scenario.get("engines", {})
        if scenario_id in scenarios.QUICK_SCENARIOS and engine in run.QUICK_ENGINES
    }
    work = run.new_work_dir(_path(work_dir) if work_dir else None, "compare")
    print(f"work folder: {work}", file=log)
    results: dict[str, dict[str, Any]] = {}
    for scenario_id in sorted(scenarios.QUICK_SCENARIOS):
        engines = [e for e in run.QUICK_ENGINES if (scenario_id, e) in wanted]
        if engines:
            results.update(
                run.measure(
                    [scenarios.load(scenario_id)],
                    engines,
                    1,
                    work,
                    log=lambda m: print(m, file=log),
                )
            )
    after = run.merge(None, results, append=False, variant="on_demand", commit=run.head_commit())
    run.write_file(work / "measure.json", after)
    return after


def _compare(args: argparse.Namespace) -> int:
    if args.quick == (args.after is not None):
        print("give <after>, or --quick without it", file=sys.stderr)
        return 2
    before = _read_measure(args.before)
    if before is None:
        return 1
    log = sys.stderr if args.json else sys.stdout
    if args.quick:
        after = _compare_quick(before, args.work_dir, log)
        assert after is not None
        pairs = {(s, e) for s, v in after["scenarios"].items() for e in v["engines"]}
        before = _only_pairs(before, pairs)
    else:
        loaded = _read_measure(args.after)
        if loaded is None:
            return 1
        after = loaded
    result = compare.compare(before, after)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print("\n".join(compare_lines(result)))
    return 0


def _report(args: argparse.Namespace) -> int:
    before_path = _given(args.before, BEFORE_FILE)
    after_path = _given(args.after, AFTER_FILE)
    inputs = [run.read_file(before_path), run.read_file(after_path)]
    for path, data in zip((before_path, after_path), inputs, strict=True):
        if data is None:
            print(f"{path} does not exist", file=sys.stderr)
            return 1
    notes_path = _given(args.explanations, EXPLANATIONS_FILE)
    notes = json.loads(notes_path.read_text(encoding="utf-8")) if notes_path.is_file() else []
    docs = experiments.documents(_given(args.experiments, EXPERIMENTS_DIR))
    assert inputs[0] is not None and inputs[1] is not None
    text = report.build(inputs[0], inputs[1], docs, notes)
    out = _given(args.out, REPORT_FILE)
    if args.check:
        if not out.is_file():
            print(f"{out} does not exist", file=sys.stderr)
            return 1
        written = out.read_bytes().decode("utf-8").replace("\r\n", "\n")
        if written != text:
            print(f"{out} differs from the regenerated report", file=sys.stderr)
            return 1
        print(f"{out} is up to date")
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(text.encode("utf-8"))
    print(f"written: {out}")
    return 0


def _experiments(args: argparse.Namespace) -> int:
    folder = _given(args.dir, EXPERIMENTS_DIR)
    if args.check:
        violations = experiments.check(folder)
        for violation in violations:
            print(violation, file=sys.stderr)
        if violations:
            return 1
        print(f"{len(experiments.files(folder))} experiment file(s) valid")
        return 0
    for doc in experiments.documents(folder):
        print(experiments.line(doc))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "generate":
        written = generate.write_all()
        print(f"{len(written)} files written under {scenarios.SCENARIOS_DIR}")
        return 0
    handlers = {
        "run": _run,
        "local": _local,
        "maintainability": _maintainability,
        "summary": _summary,
        "compare": _compare,
        "report": _report,
        "experiments": _experiments,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
