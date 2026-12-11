"""The only bench module tied to the version of the code (SPEC 4.6).

The scenario files are purely temporal and never change; this module turns them into what the
API of the measured code accepts. The plan reads no resource since T06: a plan request names its
engine and the profile `repro`, and every manual event still carries `cost_pct: 100`.
"""

from __future__ import annotations

import copy
from typing import Any


def plan_body(request: dict[str, Any], engine: str) -> dict[str, Any]:
    body = copy.deepcopy(request)
    body["engine"] = engine
    body["profile"] = "repro"
    return body


def manual_body(manual: dict[str, Any]) -> Any:
    body = copy.deepcopy(manual)
    for event in body.get("events", []):
        event.setdefault("cost_pct", 100)
    return body


def local_plan_body(engine: str, base: str) -> dict[str, Any]:
    """Body of `POST plans` on a real database: the stored preferences, one engine."""
    return plan_body({"base": base}, engine)
