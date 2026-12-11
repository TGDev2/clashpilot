"""Command line of the bench: `node scripts/bench.mjs <command>` (SPEC 4.6).

Commands: `generate`, `run`, `local`, `maintainability`, `summary`. Relative paths are read from
the folder the command was launched in (`BENCH_CALLER_CWD`, set by `scripts/bench.mjs`).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from planbench import generate, maintainability, run, scenarios

WORK_DIR_HELP = (
    "parent of the new work folder of this call (default: data/bench/tmp of the repository); "
    "the bench never deletes it"
)


def _path(raw: str) -> Path:
    path = Path(raw)
    caller = os.environ.get("BENCH_CALLER_CWD")
    return path if path.is_absolute() or not caller else Path(caller) / path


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
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
