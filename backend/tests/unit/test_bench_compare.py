"""Unit tests of the pure bench modules `compare`, `report` and `experiments` (SPEC 4.6)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[2]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from planbench import compare, experiments, report  # noqa: E402


def entry(
    goal: int | None = 10, median: float = 1.0, passes: int = 1, **proof: Any
) -> dict[str, Any]:
    return {
        "status": "ok",
        "fingerprint": "f",
        "quality": {
            "planned": 3,
            "goal_finish_s": goal,
            "idle_s": {"builder": 5},
            "sleep_ends": 0,
            "logins_per_day": 1.0,
        },
        "proof": {"kind": "heuristic", "bound": None, "gap": None, **proof},
        "seconds": {"median": median, "passes": [median] * passes},
    }


def measure(**engines: dict[str, Any]) -> dict[str, Any]:
    return {"format": "planbench/1", "scenarios": {"home-small-strict": {"engines": engines}}}


def test_a_goal_that_is_no_longer_planned_is_worse_and_a_planned_one_is_better() -> None:
    worse = compare.compare(measure(a=entry(goal=10)), measure(a=entry(goal=None)))
    better = compare.compare(measure(a=entry(goal=None)), measure(a=entry(goal=10)))
    assert [i["metric"] for i in worse["degraded"]] == ["goal_finish_s"]
    assert [i["metric"] for i in better["improved"]] == ["goal_finish_s"]


def test_a_gap_is_only_compared_when_both_sides_have_one() -> None:
    result = compare.compare(measure(a=entry(gap=None)), measure(a=entry(gap=4.0)))
    assert result["improved"] == [] and result["degraded"] == []


def test_a_zero_time_is_never_improved_or_degraded() -> None:
    assert compare.time_rule(0.0, 5.0) == 0


def test_two_errors_on_the_same_pair_change_nothing() -> None:
    error = {"status": "error", "fingerprint": "f", "message": "boom"}
    result = compare.compare(measure(a=error), measure(a=error))
    assert result["improved"] == [] and result["degraded"] == [] and result["verdict"] == "abandon"


def test_size_follows_smaller_is_better_and_the_time_rule_for_verify_seconds() -> None:
    before = {"maintainability": {"engine": {"loc": 10}, "verify_seconds": 100.0}}
    after = {"maintainability": {"engine": {"loc": 9}, "verify_seconds": 150.0}}
    rows = {row["metric"]: row["verdict"] for row in compare.compare_size(before, after)}
    assert rows == {"loc": 1, "verify_seconds": 0}


def test_numbers_are_written_without_noise() -> None:
    assert report.number(3.0) == "3"
    assert report.number(0.125) == "0.125"
    assert report.number(1797084000) == "1797084000"
    assert report.number(None) == "—"
    assert report.gap(10, 7) == "-3" and report.gap(7, 10) == "+3" and report.gap("a", "a") == "="


def test_the_report_is_the_same_text_twice_and_holds_no_date() -> None:
    before = measure(rollout=entry(goal=10))
    after = measure(rollout=entry(goal=12))
    first = report.build(before, after, [], [])
    assert first == report.build(before, after, [], [])
    assert "home-small-strict · rollout · goal_finish_s : 10 → 12" in first
    assert first.endswith("\n") and "\r" not in first


def test_experiments_check_names_each_violation_with_its_file(tmp_path: Path) -> None:
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "other.json").write_text(json.dumps({"id": "other"}), encoding="utf-8")
    messages = experiments.check(tmp_path)
    assert len(messages) == 2
    assert messages[0].startswith("bad.json:") and messages[1].startswith("other.json:")
    assert experiments.check(tmp_path / "absent") == []
