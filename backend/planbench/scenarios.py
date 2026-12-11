"""Scenario folders: loading and fingerprint.

A scenario is a folder of `backend/planbench/scenarios/<id>/` holding six JSON files. Its
fingerprint is the SHA-256 of the canonical JSON (sorted keys, no spaces) of those six files, so
neither key order, indentation nor line endings change it.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCENARIOS_DIR = Path(__file__).resolve().parent / "scenarios"
FILES = ("scenario", "pack", "export", "manual", "schedule", "request")
SCENARIO_IDS = (
    "home-small-progress",
    "home-small-strict",
    "home-medium-th-strict",
    "home-large-strict",
    "home-xlarge-progress",
    "home-events-strict",
    "home-war-cwl",
    "home-magic-items",
    "builder-small-strict",
    "builder-medium-progress",
)
QUICK_SCENARIOS = ("home-small-strict", "builder-small-strict")


@dataclass(frozen=True)
class Scenario:
    id: str
    folder: Path
    docs: dict[str, Any]
    fingerprint: str

    @property
    def meta(self) -> dict[str, Any]:
        value: dict[str, Any] = self.docs["scenario"]
        return value


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def read_docs(folder: Path) -> dict[str, Any]:
    return {
        name: json.loads((folder / f"{name}.json").read_text(encoding="utf-8")) for name in FILES
    }


def fingerprint(folder: Path) -> str:
    """SHA-256 of the canonical JSON of the six files of the scenario folder."""
    return hashlib.sha256(canonical(read_docs(Path(folder))).encode("utf-8")).hexdigest()


def load(scenario_id: str, root: Path = SCENARIOS_DIR) -> Scenario:
    folder = root / scenario_id
    if not folder.is_dir():
        raise ValueError(f"unknown scenario {scenario_id!r} (no folder {folder})")
    docs = read_docs(folder)
    return Scenario(scenario_id, folder, docs, fingerprint(folder))
