"""Measures through the API (SPEC 4.6, ADR-T3): a new application on a new data folder for every
scenario, engine and pass, a fixed clock, the `repro` profile, `POST plans` timed by
`time.perf_counter`, quality computed by `planbench.metrics` from the plan's assignments.

Nothing is ever deleted: each call creates its own work folder (under `data/bench/tmp/` of the
repository unless `--work-dir` says otherwise) and leaves it in place, success or error.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import statistics
import subprocess
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from planbench import adapter, metrics
from planbench.scenarios import Scenario

FORMAT = "planbench/1"
REPO = Path(__file__).resolve().parents[2]
DEFAULT_WORK_DIR = REPO / "data" / "bench" / "tmp"
ENGINES = ("baseline", "rollout", "cpsat", "auto")
QUICK_ENGINES = ("baseline", "rollout")
DB_NAME = "clashpilot.db"


class MismatchError(Exception):
    """`--append-passes` met a pair whose fingerprint, quality or proof differ from the file."""


def new_work_dir(parent: Path | None, prefix: str) -> Path:
    """A new folder under `parent` (default `data/bench/tmp/`), never removed by the bench."""
    root = Path(parent) if parent is not None else DEFAULT_WORK_DIR
    root.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=f"{prefix}-{time.strftime('%Y%m%d-%H%M%S')}-", dir=root))


def head_commit() -> str:
    done = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True, check=False
    )
    return done.stdout.strip() if done.returncode == 0 else "unknown"


# --------------------------------------------------------------------------- one application


class _Api:
    """The application on one data folder, with the scenario clock."""

    def __init__(self, data_dir: Path, clock: int) -> None:
        from fastapi.testclient import TestClient

        from clashpilot.api.app import create_app
        from clashpilot.settings import Settings

        data_dir.mkdir(parents=True, exist_ok=True)
        settings = Settings(data_dir=data_dir, frontend_dist=data_dir / "no-frontend")
        self.client = TestClient(create_app(settings, clock=lambda: clock))

    def call(self, method: str, url: str, expected: Sequence[int], **kwargs: Any) -> Any:
        response = self.client.request(method, url, **kwargs)
        if response.status_code not in expected:
            raise RuntimeError(f"{method} {url} -> {response.status_code}: {response.text[:500]}")
        return response.json() if response.content else None


def _install(api: _Api, scenario: Scenario, variant: str) -> str:
    docs = scenario.docs
    api.call("POST", "/api/gamedata/packs", (200, 201), json=docs["pack"])
    api.call("PUT", f"/api/gamedata/packs/{docs['pack']['pack_id']}/active", (200,))
    raw = json.dumps(docs["export"]).encode("utf-8")
    imported = api.call(
        "POST",
        "/api/villages/import",
        (200, 201),
        content=raw,
        headers={"content-type": "application/json"},
    )
    village = str(imported["village_id"])
    manual = adapter.manual_body(docs["manual"], scenario.id, variant)
    api.call("PUT", f"/api/villages/{village}/manual", (200,), json=manual)
    api.call("PUT", f"/api/villages/{village}/schedule", (200,), json=docs["schedule"])
    return village


def _sleep_windows(api: _Api, village: str, days: int) -> list[list[int]]:
    preview = api.call(
        "GET", f"/api/villages/{village}/schedule/preview", (200,), params={"days": days}
    )
    return [list(window) for window in preview["sleep"]]


def _proof(plan: dict[str, Any]) -> dict[str, Any]:
    proof = plan["proof"]
    return {"kind": proof["kind"], "bound": proof.get("bound"), "gap": proof.get("gap_abs")}


def _base_query(request: dict[str, Any]) -> dict[str, str]:
    base = request.get("base", "home")
    return {} if base == "home" else {"base": str(base)}


def _steps(
    api: _Api, village: str, plan: dict[str, Any], scenario: Scenario, engine: str
) -> tuple[dict[str, Any], list[str]]:
    """The scenario's follow-up steps (replanning, advisor); the latest plan after them."""
    done: list[str] = []
    query = _base_query(scenario.docs["request"])
    for step in scenario.meta.get("steps", []):
        if "event" in step:
            url = f"/api/villages/{village}/plans/{plan['plan_id']}/events"
            api.call("POST", url, (200, 201), json=step["event"], params=query)
            plan = api.call("GET", f"/api/villages/{village}/plans/latest", (200,), params=query)
            done.append(f"event:{step['event']['type']}")
        elif "compare" in step:
            body = {**step["compare"], "engine": engine, "profile": "repro"}
            answer = api.call("POST", f"/api/villages/{village}/items/compare", (200,), json=body)
            done.append(f"compare:{answer['status']}")
    return plan, done


@dataclass
class Pass:
    seconds: float
    quality: dict[str, Any]
    proof: dict[str, Any]
    score: float
    steps: list[str]


def measure_once(scenario: Scenario, engine: str, data_dir: Path, variant: str) -> Pass:
    """One pass of one engine on one scenario, on a new application and data folder."""
    meta = scenario.meta
    api = _Api(data_dir, int(meta["clock"]))
    village = _install(api, scenario, variant)
    body = adapter.plan_body(scenario.docs["request"], engine, variant)
    started = time.perf_counter()
    plan = api.call("POST", f"/api/villages/{village}/plans", (201,), json=body)
    seconds = time.perf_counter() - started
    plan, steps = _steps(api, village, plan, scenario, engine)
    sleep = _sleep_windows(api, village, int(plan["horizon_days"]))
    quality = metrics.quality(
        plan["assignments"],
        lanes=meta["lanes"],
        now=int(plan["now"]),
        sleep=sleep,
        target=meta.get("target"),
    )
    return Pass(seconds, quality, _proof(plan), float(plan["score"]), steps)


def _entry(scenario_fingerprint: str | None, passes: list[Pass]) -> dict[str, Any]:
    first = passes[0]
    for other in passes[1:]:
        if (other.quality, other.proof) != (first.quality, first.proof):
            return {
                "status": "error",
                "fingerprint": scenario_fingerprint,
                "message": "two passes gave different quality or proof",
            }
    times = [round(p.seconds, 6) for p in passes]
    entry: dict[str, Any] = {
        "status": "ok",
        "fingerprint": scenario_fingerprint,
        "quality": first.quality,
        "proof": first.proof,
        "score": first.score,
        "seconds": {"median": statistics.median(times), "passes": times},
    }
    if first.steps:
        entry["steps"] = first.steps
    return entry


def _error(scenario_fingerprint: str | None, error: BaseException) -> dict[str, Any]:
    message = f"{type(error).__name__}: {error}".strip() or type(error).__name__
    return {"status": "error", "fingerprint": scenario_fingerprint, "message": message}


def measure(
    scenarios: Sequence[Scenario],
    engines: Sequence[str],
    passes: int,
    work: Path,
    variant: str = "on_demand",
    log: Callable[[str], None] = print,
) -> dict[str, dict[str, Any]]:
    """`{scenario_id: {"tasks", "engines": {engine: entry}}}`, passes alternating engines."""
    results: dict[str, dict[str, Any]] = {}
    for scenario in scenarios:
        done: dict[str, list[Pass]] = {engine: [] for engine in engines}
        failed: dict[str, dict[str, Any]] = {}
        for index in range(passes):
            for engine in engines:
                if engine in failed:
                    continue
                data_dir = work / scenario.id / variant / f"{engine}-pass{index + 1}"
                try:
                    one = measure_once(scenario, engine, data_dir, variant)
                except Exception as error:  # recorded, the other pairs go on
                    failed[engine] = _error(scenario.fingerprint, error)
                    log(f"{scenario.id} {engine} pass {index + 1}: error {error}")
                    continue
                done[engine].append(one)
                log(f"{scenario.id} {engine} pass {index + 1}: {one.seconds:.3f} s")
        results[scenario.id] = {
            "tasks": scenario.meta["tasks"],
            "engines": {
                engine: failed.get(engine) or _entry(scenario.fingerprint, done[engine])
                for engine in engines
            },
        }
    return results


# --------------------------------------------------------------------------- measure files


def read_file(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def write_file(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def _section(data: dict[str, Any], variant: str) -> dict[str, Any]:
    if variant == "tracked":
        informational = data.setdefault("informational", {})
        tracked: dict[str, Any] = informational.setdefault("tracked", {"scenarios": {}})
        return tracked.setdefault("scenarios", {})  # type: ignore[no-any-return]
    return data.setdefault("scenarios", {})  # type: ignore[no-any-return]


COMPARED = ("fingerprint", "quality", "proof")


def merge(
    existing: dict[str, Any] | None,
    results: dict[str, dict[str, Any]],
    *,
    append: bool,
    variant: str,
    commit: str,
) -> dict[str, Any]:
    """The file after the call: each measured pair replaced, or its passes appended.

    Raises MismatchError (nothing written) when an appended pair differs from the file.
    """
    data = json.loads(json.dumps(existing)) if existing is not None else {}
    data.setdefault("format", FORMAT)
    replaced_any = False
    section = _section(data, variant)
    for scenario_id, measured in results.items():
        stored = section.setdefault(scenario_id, {"tasks": measured["tasks"], "engines": {}})
        stored["tasks"] = measured["tasks"]
        engines = stored.setdefault("engines", {})
        for engine, entry in measured["engines"].items():
            old = engines.get(engine)
            if not append or old is None:
                engines[engine] = entry
                replaced_any = True
                continue
            if old.get("status") != "ok" or entry.get("status") != "ok":
                if old.get("status") != entry.get("status"):
                    raise MismatchError(f"{scenario_id} {engine}: status differs from the file")
                continue  # two errors: the file keeps its own
            for key in COMPARED:
                if old.get(key) != entry.get(key):
                    raise MismatchError(f"{scenario_id} {engine}: {key} differs from the file")
            times = [*old["seconds"]["passes"], *entry["seconds"]["passes"]]
            old["seconds"] = {"median": statistics.median(times), "passes": times}
    # The commit names the measured code: set by a new file or a plain run, never by an append.
    if existing is None or "commit" not in data or (replaced_any and not append):
        data["commit"] = commit
    return data


# --------------------------------------------------------------------------- local database


def local_villages(db: Path) -> list[str]:
    with sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True) as connection:
        rows = connection.execute("SELECT village_id FROM villages ORDER BY village_id").fetchall()
    return [str(row[0]) for row in rows]


def _not_ready(api: _Api, village: str) -> str | None:
    """Why a village of the database cannot be measured, None when it can."""
    packs = api.call("GET", "/api/gamedata/packs", (200,))
    if not any(pack.get("active") for pack in packs):
        return "no active pack"
    for url, what in (("state", "export"), ("schedule", "schedule")):
        if api.client.get(f"/api/villages/{village}/{url}").status_code != 200:
            return f"no {what}"
    return None


def _local_once(api: _Api, village: str, base: str, engine: str) -> Pass:
    body = adapter.local_plan_body(engine, base)
    started = time.perf_counter()
    plan = api.call("POST", f"/api/villages/{village}/plans", (201,), json=body)
    seconds = time.perf_counter() - started
    lanes: dict[str, int] = {}
    for assignment in plan["assignments"]:
        lane = assignment["lane"]
        lanes[lane] = max(lanes.get(lane, 0), int(assignment["lane_slot"]) + 1)
    sleep = _sleep_windows(api, village, int(plan["horizon_days"]))
    quality = metrics.quality(
        plan["assignments"], lanes=lanes, now=int(plan["now"]), sleep=sleep, target=None
    )
    return Pass(seconds, quality, _proof(plan), float(plan["score"]), [])


def measure_local(
    data_dir: Path,
    engines: Sequence[str],
    passes: int,
    work: Path,
    log: Callable[[str], None] = print,
) -> dict[str, dict[str, Any]]:
    """Each village of a ClashPilot database (both bases), measured on a copy of the database
    made in the work folder; the database itself is only read by a file copy."""
    source = Path(data_dir) / DB_NAME
    if not source.is_file():
        raise FileNotFoundError(f"{source} does not exist")
    copy_dir = work / "copy"
    copy_dir.mkdir(parents=True)
    for suffix in ("", "-wal"):
        if Path(f"{source}{suffix}").is_file():
            shutil.copyfile(f"{source}{suffix}", copy_dir / f"{DB_NAME}{suffix}")
    api = _Api(copy_dir, int(time.time()))
    results: dict[str, dict[str, Any]] = {}
    for village in local_villages(copy_dir / DB_NAME):
        why = _not_ready(api, village)
        if why is not None:
            log(f"{village}: not measured ({why})")
            continue
        for base in ("home", "builder"):
            done: dict[str, list[Pass]] = {engine: [] for engine in engines}
            failed: dict[str, dict[str, Any]] = {}
            for index in range(passes):
                for engine in engines:
                    if engine in failed:
                        continue
                    try:
                        one = _local_once(api, village, base, engine)
                    except Exception as error:
                        failed[engine] = _error(None, error)
                        log(f"{village} {base} {engine}: error {error}")
                        continue
                    done[engine].append(one)
                    log(f"{village} {base} {engine} pass {index + 1}: {one.seconds:.3f} s")
            results[f"local:{village}:{base}"] = {
                "village": village,
                "base": base,
                "engines": {
                    engine: failed.get(engine) or _entry(None, done[engine]) for engine in engines
                },
            }
    return results
