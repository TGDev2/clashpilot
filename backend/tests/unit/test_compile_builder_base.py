"""Unit tests of the builder base compilation beyond the E30 acceptance tests: the running jobs
stay with their own village."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from clashpilot.gamedata.pack import GamePack, load_pack
from clashpilot.ingest.export import parse_export
from clashpilot.ingest.state import VillageSnapshot
from clashpilot.planning.compile import builder_base_estimate, running_jobs

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
NOW = 1_795_852_800


def _pack() -> GamePack:
    path = FIXTURES / "packs" / "fictional_pack_builder_base.json"
    return load_pack(json.loads(path.read_text(encoding="utf-8")))


def _snapshot(doc: dict[str, Any] | None = None) -> VillageSnapshot:
    path = FIXTURES / "exports" / "fictional_export_builder_base.json"
    return parse_export(doc or json.loads(path.read_text(encoding="utf-8")), NOW)


def test_running_jobs_of_each_base() -> None:
    builder = running_jobs(_snapshot(), _pack(), NOW, "builder")
    home = running_jobs(_snapshot(), _pack(), NOW)

    assert [(ref.task_id, ref.lane) for ref in builder] == [
        ("9400004:0:2", "builder"),
        ("9400005:0:2", "builder"),
        ("9400006:0:2", "lab"),
        ("9400007:0:2", "builder"),
    ]
    assert [ref.task_id for ref in home] == ["9300004:0:2"]


def test_builder_base_estimate_skips_the_extra_worker() -> None:
    path = FIXTURES / "exports" / "fictional_export_builder_base.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["buildings2"][3]["extra"] = True

    assert builder_base_estimate(_snapshot(doc), _pack()) == 2
