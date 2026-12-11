"""The comparison rule of the bench (SPEC 4.6, ADR-T4): two measure files in, one result out.

Pure: no I/O, no clock, the inputs are left unchanged.

A quality or proof measure is better or worse as soon as its value differs (the `repro` profile is
deterministic), `logins_per_day` within 0.001 excepted; a time is better only at half or less and
worse only at double or more; two scenarios with different fingerprints are not compared. The
verdict of an experiment is `keep` when something improved and nothing degraded.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from planbench.scenarios import SCENARIO_IDS

ENGINE_ORDER = ("baseline", "rollout", "cpsat", "auto")
PROOF_ORDER = {"heuristic": 0, "feasible": 1, "optimal_window": 2}
LOGINS_TOLERANCE = 0.001
TIME_IMPROVED = 0.5
TIME_DEGRADED = 2.0
TIME_METRIC = "seconds.median"
SIZE_KEYS = ("files", "loc", "functions", "complexity_sum", "complexity_max")
BUCKETS = ("improved", "degraded", "unchanged")

Measure = Mapping[str, Any]
# A judge returns +1 (after is better), -1 (after is worse) or 0.
Judge = Callable[[Any, Any], int]


def scenario_key(scenario_id: str) -> tuple[int, int, str]:
    known = SCENARIO_IDS.index(scenario_id) if scenario_id in SCENARIO_IDS else len(SCENARIO_IDS)
    return (known, 0, scenario_id)


def engine_key(engine: str) -> tuple[int, str]:
    known = ENGINE_ORDER.index(engine) if engine in ENGINE_ORDER else len(ENGINE_ORDER)
    return (known, engine)


def _sign(better: bool, worse: bool) -> int:
    return 1 if better else -1 if worse else 0


def smaller_is_better(before: Any, after: Any) -> int:
    if before is None or after is None:
        return _sign(before is None and after is not None, before is not None and after is None)
    return _sign(after < before, after > before)


def bigger_is_better(before: Any, after: Any) -> int:
    return _sign(after > before, after < before)


def smaller_within_tolerance(before: float, after: float) -> int:
    difference = round(after - before, 9)
    if abs(difference) <= LOGINS_TOLERANCE:
        return 0
    return _sign(difference < 0, difference > 0)


def proof_kind(before: str, after: str) -> int:
    return bigger_is_better(PROOF_ORDER[before], PROOF_ORDER[after])


def proof_gap(before: float | None, after: float | None) -> int:
    """A gap is only compared when both sides have one."""
    if before is None or after is None:
        return 0
    return smaller_is_better(before, after)


def time_rule(before: float, after: float) -> int:
    """Better at half or less, worse at double or more, else unchanged."""
    if before <= 0:
        return 0
    return _sign(after <= TIME_IMPROVED * before, after >= TIME_DEGRADED * before)


def measures_of(entry: Measure) -> dict[str, tuple[Any, Judge]]:
    quality = entry["quality"]
    proof = entry["proof"]
    measures: dict[str, tuple[Any, Judge]] = {
        "planned": (quality["planned"], bigger_is_better),
        "goal_finish_s": (quality["goal_finish_s"], smaller_is_better),
        "sleep_ends": (quality["sleep_ends"], smaller_is_better),
        "logins_per_day": (quality["logins_per_day"], smaller_within_tolerance),
        "proof.kind": (proof["kind"], proof_kind),
        "proof.gap": (proof.get("gap"), proof_gap),
        TIME_METRIC: (entry["seconds"]["median"], time_rule),
    }
    for lane, idle in quality["idle_s"].items():
        measures[f"idle_s.{lane}"] = (idle, smaller_is_better)
    return measures


def scenarios_of(data: Measure) -> Mapping[str, Any]:
    scenarios = data.get("scenarios", {})
    return scenarios if isinstance(scenarios, Mapping) else {}


def _item(scenario: str, engine: str, metric: str, before: Any, after: Any) -> dict[str, Any]:
    return {
        "scenario": scenario,
        "engine": engine,
        "metric": metric,
        "before": before,
        "after": after,
    }


def _compare_pair(
    scenario: str, engine: str, before: Measure, after: Measure, result: dict[str, Any]
) -> None:
    errors = (before.get("status") == "error", after.get("status") == "error")
    if errors == (True, True):
        return
    if any(errors):
        bucket = "degraded" if errors[1] else "improved"
        result[bucket].append(
            _item(scenario, engine, "status", before.get("status"), after.get("status"))
        )
        return
    kept = measures_of(after)
    for metric, (old, judge) in measures_of(before).items():
        if metric not in kept:
            continue
        new = kept[metric][0]
        verdict = judge(old, new)
        bucket = "improved" if verdict > 0 else "degraded" if verdict < 0 else "unchanged"
        result[bucket].append(_item(scenario, engine, metric, old, new))


def compare(before: Measure, after: Measure) -> dict[str, Any]:
    """`{improved, degraded, unchanged, not_comparable, missing, verdict}` of two measure files.

    `improved`, `degraded` and `unchanged` hold `{scenario, engine, metric, before, after}`;
    `not_comparable` holds `{scenario, engine, before, after}` (the two fingerprints); `missing`
    holds `{scenario, engine, absent}`, `absent` being `before` or `after` and `engine` null when
    the whole scenario is absent from that side. Only `improved` and `degraded` decide the verdict.
    """
    old, new = scenarios_of(before), scenarios_of(after)
    result: dict[str, Any] = {key: [] for key in (*BUCKETS, "not_comparable", "missing")}
    for scenario in sorted(set(old) | set(new), key=scenario_key):
        for side, present, absent in (("before", old, new), ("after", new, old)):
            if scenario in absent and scenario not in present:
                result["missing"].append({"scenario": scenario, "engine": None, "absent": side})
        if scenario not in old or scenario not in new:
            continue
        engines_old = old[scenario].get("engines", {})
        engines_new = new[scenario].get("engines", {})
        for engine in sorted(set(engines_old) | set(engines_new), key=engine_key):
            if engine not in engines_old or engine not in engines_new:
                absent = "before" if engine not in engines_old else "after"
                result["missing"].append({"scenario": scenario, "engine": engine, "absent": absent})
                continue
            first, second = engines_old[engine], engines_new[engine]
            if first.get("fingerprint") != second.get("fingerprint"):
                result["not_comparable"].append(
                    {
                        "scenario": scenario,
                        "engine": engine,
                        "before": first.get("fingerprint"),
                        "after": second.get("fingerprint"),
                    }
                )
                continue
            _compare_pair(scenario, engine, first, second, result)
    result["verdict"] = "keep" if result["improved"] and not result["degraded"] else "abandon"
    return result


def compare_size(before: Measure, after: Measure) -> list[dict[str, Any]]:
    """The maintainability measures present on both sides, with `verdict` +1 / -1 / 0.

    Smaller is better for files, loc, functions and the two complexities; `verify_seconds`
    follows the time rule. Never part of the verdict of an experiment.
    """
    old = before.get("maintainability") or {}
    new = after.get("maintainability") or {}
    rows: list[dict[str, Any]] = []
    for group, values in old.items():
        if not isinstance(values, Mapping):
            continue
        other = new.get(group)
        if not isinstance(other, Mapping):
            continue
        for key in SIZE_KEYS:
            if key in values and key in other:
                rows.append(_size_row(group, key, values[key], other[key], smaller_is_better))
    if _number(old.get("verify_seconds")) and _number(new.get("verify_seconds")):
        rows.append(
            _size_row(
                "verify", "verify_seconds", old["verify_seconds"], new["verify_seconds"], time_rule
            )
        )
    return rows


def _number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _size_row(group: str, key: str, before: Any, after: Any, judge: Judge) -> dict[str, Any]:
    return {
        "group": group,
        "metric": key,
        "before": before,
        "after": after,
        "verdict": judge(before, after),
    }
