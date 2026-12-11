"""`boosted_snapshot` (ADR-A3): the cases beside those of the C04 acceptance tests."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

from clashpilot.gamedata.pack import load_pack
from clashpilot.ingest.state import RunningJob, VillageSnapshot
from clashpilot.planning.service import boosted_snapshot

PACK_FILE = Path(__file__).resolve().parents[1] / "fixtures" / "packs" / "fictional_pack_items.json"
# Its builder potion is x10 for 3600 s.
PACK = load_pack(json.loads(PACK_FILE.read_text(encoding="utf-8")))

T = 1_794_211_200
MORTAR = 9000008  # builder lane
SPELL = 9000009  # lab lane
NOT_IN_PACK = 1234567


def job(data_id: int, left: int) -> RunningJob:
    return RunningJob(data_id, T + left, 2, "buildings", "home")


def snapshot(boost: int, *running: RunningJob) -> VillageSnapshot:
    return VillageSnapshot("FICTIF", T, T, running=running, boosts={"builder_boost": boost})


def test_a_boost_longer_than_a_potion_counts_for_one_potion() -> None:
    (after,) = boosted_snapshot(snapshot(7200, job(MORTAR, 86400)), PACK, "home").running
    assert after.finish_at == T + 86400 - 3600 * 9


def test_a_helper_job_is_shortened_and_keeps_its_other_fields() -> None:
    before = dataclasses.replace(job(MORTAR, 7200), extra=True, helper=True)
    (after,) = boosted_snapshot(snapshot(1800, before), PACK, "home").running
    assert after == dataclasses.replace(before, finish_at=T + 720)


def test_a_job_off_the_builder_lane_or_unknown_to_the_pack_keeps_its_end() -> None:
    running = (job(SPELL, 7200), job(NOT_IN_PACK, 7200))
    assert boosted_snapshot(snapshot(1800, *running), PACK, "home").running == running


def test_the_builder_base_reads_the_export_as_it_is() -> None:
    exported = snapshot(1800, job(MORTAR, 7200))
    assert boosted_snapshot(exported, PACK, "builder") is exported
