"""The only bench module tied to the version of the code (SPEC 4.6).

The scenario files are purely temporal and never change; this module turns them into what the
API of the measured code accepts. The plan reads no resource since T06: a plan request names its
engine and the profile `repro`; since T09 a manual event carries no `cost_pct`, so the manual
input is sent as the scenario holds it.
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
    return copy.deepcopy(manual)


def local_plan_body(engine: str, base: str) -> dict[str, Any]:
    """Body of `POST plans` on a real database: the stored preferences, one engine."""
    return plan_body({"base": base}, engine)
