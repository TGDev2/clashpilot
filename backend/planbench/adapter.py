"""The only bench module tied to the version of the code (SPEC 4.6).

The scenario files are purely temporal and never change; this module turns them into what the
API of the measured code accepts. Before the removal of resources: every plan request is farmed
on demand, every manual event carries `cost_pct: 100`, and the informational `tracked` variant
adds the stocks and rates of `backend/planbench/economy/<id>.json`.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

ECONOMY_DIR = Path(__file__).resolve().parent / "economy"
VARIANTS = ("on_demand", "tracked")


def plan_body(request: dict[str, Any], engine: str, variant: str = "on_demand") -> dict[str, Any]:
    body = copy.deepcopy(request)
    body["engine"] = engine
    body["profile"] = "repro"
    body["farm_mode"] = "tracked" if variant == "tracked" else "on_demand"
    return body


def manual_body(manual: dict[str, Any], scenario_id: str, variant: str = "on_demand") -> Any:
    body = copy.deepcopy(manual)
    for event in body.get("events", []):
        event.setdefault("cost_pct", 100)
    if variant == "tracked":
        path = ECONOMY_DIR / f"{scenario_id}.json"
        if not path.is_file():
            raise ValueError(f"no tracked variant for {scenario_id} ({path} is missing)")
        body.update(json.loads(path.read_text(encoding="utf-8")))
    return body


def local_plan_body(engine: str, base: str) -> dict[str, Any]:
    """Body of `POST plans` on a real database: the stored preferences, one engine."""
    return plan_body({"base": base}, engine)
