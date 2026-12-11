"""Audit probe C04: a boost running in the village export must reach the plan.

Rule 4 of the brief wants the running potions taken into account. The export parser only adds a
snapshot warning ("Un boost est actif : les timers peuvent être faussés"), shown on the import page.
`POST plans` neither shifts the running jobs nor repeats the warning: the player who reads
"Que faire maintenant ?" sees a plan built on timers the app itself declared unreliable.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

_SOURCE = Path(__file__).with_name("test_war_windows_acceptance.py")
_spec = importlib.util.spec_from_file_location("running_boost_fixture", _SOURCE)
assert _spec is not None and _spec.loader is not None
fx = importlib.util.module_from_spec(_spec)
sys.modules["running_boost_fixture"] = fx
_spec.loader.exec_module(fx)


def _plan(tmp_path: Path, boosts: dict[str, int] | None) -> dict[str, Any]:
    original = fx.load

    def load_with_boosts(path: Path) -> dict[str, Any]:
        doc: dict[str, Any] = original(path)
        if boosts is not None and path == fx.CRITICAL_EXPORT:
            doc["boosts"] = boosts
        return doc

    fx.load = load_with_boosts
    try:
        v = fx.make_village(tmp_path, token=None, profile=fx.AWAKE_PROFILE)
    finally:
        fx.load = original
    state = v.client.get(v.url("/state")).json()
    assert bool(state["warnings"]) == (boosts is not None), state["warnings"]
    plan: dict[str, Any] = fx.post_plan(v)
    return plan


def test_an_active_boost_changes_the_plan_or_is_flagged_in_it(tmp_path: Path) -> None:
    without = _plan(tmp_path / "a", None)
    with_boost = _plan(tmp_path / "b", {"builder_boost": 3600})
    changed = fx.placed(with_boost) != fx.placed(without)
    flagged = set(with_boost["warnings"]) != set(without["warnings"])
    assert changed or flagged, "AUDIT-C04 running boost: same plan, no warning in the plan"
