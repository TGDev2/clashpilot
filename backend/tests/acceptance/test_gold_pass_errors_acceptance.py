"""Acceptance tests for T01: a malformed gold pass is refused in French, line by line. Frozen with
the task.

Guarantees (`PUT /api/villages/{id}/manual`, status 422, `detail.code` `invalid_manual_state`):

- `builder_duration_pct` of `"80"`, `0`, `101`, `true` or `80.0`: the one line "Pass or, durée des
  ouvriers : un entier de 1 à 100 est attendu (pourcentage de la durée)."; the same for
  `lab_duration_pct` with "Pass or, durée du laboratoire : ...". Both wrong: two lines, builders
  then laboratory.
- `end` of `0`, `-1`, `"5"` or `5.5`: "Pass or, fin : un entier supérieur à 0 est attendu (secondes
  depuis le 1er janvier 1970)."
- A missing key: "<label> : valeur manquante."; `{}` gives the three lines in the order builders,
  laboratory, end; an unknown key `season`: "Pass or : clé inconnue « season »."; `"x"` or `[]`
  as the gold pass: "Pass or : un objet ou null est attendu."
- Each of those answers `detail.message` "Le Pass or est invalide.".
- No line of a refused gold pass holds "Input should", "Field required" or "Extra inputs", and the
  refusal leaves the stored state as it was.
- With a malformed gold pass and `builders_total` of -1 in the same body: `detail.message` is "La
  saisie manuelle est invalide.", one line starts with "builders_total:" and the gold pass line is
  the French one. A valid gold pass and `null` are still accepted (200).

Readings fixed here:

- The village is the shared fictional pack and export of the other manual-input tests. A body is
  `{"builders_total": 1, "gold_pass": ...}` as the contract writes it, `E` being any positive
  integer instant.
- "one line" and "the lines" are the whole `detail.errors` list, compared as it is.
- The stored state is read through `GET .../manual`: a valid gold pass is saved first, a refused
  `PUT` follows, and the `GET` answer carries the same gold pass and the same `builders_total`.
- The refused `PUT`s of the contract answer 422 today as well (with English lines), so each case
  fails on the message or the lines, never on the status.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from clashpilot.api.app import create_app
from clashpilot.settings import Settings

NOW = 1_794_136_792  # one hour after the export of `fictional_export_2026-11.json`
E = NOW + 20 * 3600

BACKEND = Path(__file__).resolve().parents[2]
FIXTURES = BACKEND / "tests" / "fixtures"
PACK_V1 = FIXTURES / "packs" / "fictional_pack_v1.json"
EXPORT_V1 = FIXTURES / "exports" / "fictional_export_2026-11.json"

GOLD_MESSAGE = "Le Pass or est invalide."
MANUAL_MESSAGE = "La saisie manuelle est invalide."
PERCENT_HINT = "un entier de 1 à 100 est attendu (pourcentage de la durée)."
BUILDERS_LINE = f"Pass or, durée des ouvriers : {PERCENT_HINT}"
LAB_LINE = f"Pass or, durée du laboratoire : {PERCENT_HINT}"
END_LINE = (
    "Pass or, fin : un entier supérieur à 0 est attendu (secondes depuis le 1er janvier 1970)."
)
OBJECT_LINE = "Pass or : un objet ou null est attendu."
MISSING = {
    "builder_duration_pct": "Pass or, durée des ouvriers : valeur manquante.",
    "lab_duration_pct": "Pass or, durée du laboratoire : valeur manquante.",
    "end": "Pass or, fin : valeur manquante.",
}
ENGLISH_PARTS = ("Input should", "Field required", "Extra inputs")


def ok(response: Any, *statuses: int) -> Any:
    assert response.status_code in (statuses or (200,)), response.text
    return response.json()


@pytest.fixture
def village(tmp_path: Path) -> tuple[TestClient, str]:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    settings = Settings(data_dir=data_dir, frontend_dist=data_dir / "no-dist")
    api = TestClient(create_app(settings, clock=lambda: NOW))
    pack: dict[str, Any] = json.loads(PACK_V1.read_text(encoding="utf-8"))
    ok(api.post("/api/gamedata/packs", json=pack), 200, 201)
    ok(api.put(f"/api/gamedata/packs/{pack['pack_id']}/active"))
    found = ok(
        api.post(
            "/api/villages/import",
            content=EXPORT_V1.read_bytes(),
            headers={"content-type": "application/json"},
        ),
        200,
        201,
    )
    village_id: str = found["village_id"]
    return api, village_id


def good(**changes: Any) -> dict[str, Any]:
    """A valid gold pass, with the given keys replaced."""
    return {"builder_duration_pct": 80, "lab_duration_pct": 80, "end": E} | changes


def put(api: TestClient, village_id: str, body: dict[str, Any]) -> Any:
    return api.put(f"/api/villages/{village_id}/manual", json=body)


def refused(api: TestClient, village_id: str, gold: Any, **extra: Any) -> dict[str, Any]:
    response = put(api, village_id, {"builders_total": 1, "gold_pass": gold, **extra})
    assert response.status_code == 422, response.text
    detail: dict[str, Any] = response.json()["detail"]
    assert detail["code"] == "invalid_manual_state", detail
    return detail


def assert_french(detail: dict[str, Any], lines: list[str]) -> None:
    assert detail["message"] == GOLD_MESSAGE, detail
    assert detail["errors"] == lines, detail


# ------------------------------------------------------------------------------- the percentages


def test_a_text_percentage_gives_the_builders_line_alone(village: tuple[TestClient, str]) -> None:
    api, village_id = village
    detail = refused(api, village_id, {**good(), "builder_duration_pct": "80"})
    assert_french(detail, [BUILDERS_LINE])


@pytest.mark.parametrize("value", [0, 101, True, 80.0])
def test_a_wrong_builders_percentage_gives_the_builders_line(
    village: tuple[TestClient, str], value: Any
) -> None:
    api, village_id = village
    assert_french(refused(api, village_id, good(builder_duration_pct=value)), [BUILDERS_LINE])


@pytest.mark.parametrize("value", [0, 101, "80", 80.0])
def test_a_wrong_lab_percentage_gives_the_laboratory_line(
    village: tuple[TestClient, str], value: Any
) -> None:
    api, village_id = village
    assert_french(refused(api, village_id, good(lab_duration_pct=value)), [LAB_LINE])


def test_two_wrong_percentages_give_builders_then_laboratory(
    village: tuple[TestClient, str],
) -> None:
    api, village_id = village
    detail = refused(api, village_id, good(builder_duration_pct=0, lab_duration_pct=101))
    assert_french(detail, [BUILDERS_LINE, LAB_LINE])


# -------------------------------------------------------------------------------------- the end


@pytest.mark.parametrize("value", [0, -1, "5", 5.5])
def test_a_wrong_end_gives_the_end_line(village: tuple[TestClient, str], value: Any) -> None:
    api, village_id = village
    assert_french(refused(api, village_id, good(end=value)), [END_LINE])


# ---------------------------------------------------------------- missing, unknown, not an object


@pytest.mark.parametrize("key", sorted(MISSING))
def test_a_missing_key_gives_its_missing_line(village: tuple[TestClient, str], key: str) -> None:
    api, village_id = village
    gold = good()
    del gold[key]
    assert_french(refused(api, village_id, gold), [MISSING[key]])


def test_an_empty_gold_pass_gives_the_three_missing_lines_in_order(
    village: tuple[TestClient, str],
) -> None:
    api, village_id = village
    detail = refused(api, village_id, {})
    assert_french(
        detail,
        [MISSING["builder_duration_pct"], MISSING["lab_duration_pct"], MISSING["end"]],
    )


def test_an_unknown_key_gives_the_unknown_key_line(village: tuple[TestClient, str]) -> None:
    api, village_id = village
    detail = refused(api, village_id, {**good(), "season": 3})
    assert_french(detail, ["Pass or : clé inconnue « season »."])


@pytest.mark.parametrize("value", ["x", []])
def test_a_gold_pass_that_is_not_an_object_gives_the_object_line(
    village: tuple[TestClient, str], value: Any
) -> None:
    api, village_id = village
    assert_french(refused(api, village_id, value), [OBJECT_LINE])


# ------------------------------------------------------------- no English line, state untouched

BAD_GOLD_PASSES: dict[str, Any] = {
    "text_percentage": {**good(), "builder_duration_pct": "80"},
    "percentage_zero": good(lab_duration_pct=0),
    "end_zero": good(end=0),
    "end_float": good(end=5.5),
    "empty": {},
    "unknown_key": {**good(), "season": 3},
    "not_an_object": "x",
    "empty_list": [],
}


@pytest.mark.parametrize("name", sorted(BAD_GOLD_PASSES))
def test_no_line_is_in_english_and_the_stored_state_is_unchanged(
    village: tuple[TestClient, str], name: str
) -> None:
    api, village_id = village
    saved = ok(put(api, village_id, {"builders_total": 3, "gold_pass": good(end=E + 1)}))
    before = ok(api.get(f"/api/villages/{village_id}/manual"))
    assert before["gold_pass"] == good(end=E + 1), before
    assert saved["builders_total"] == 3

    detail = refused(api, village_id, BAD_GOLD_PASSES[name])
    lines = detail["errors"]
    assert lines, detail
    for line in lines:
        for part in ENGLISH_PARTS:
            assert part not in line, (name, line)
    assert detail["message"] == GOLD_MESSAGE, detail

    after = ok(api.get(f"/api/villages/{village_id}/manual"))
    assert after["gold_pass"] == good(end=E + 1), after
    assert after["builders_total"] == 3, after


# ----------------------------------------------------------------------- with another bad field


def test_a_bad_builders_total_beside_a_bad_gold_pass_keeps_the_general_message(
    village: tuple[TestClient, str],
) -> None:
    api, village_id = village
    response = put(
        api,
        village_id,
        {"builders_total": -1, "gold_pass": good(builder_duration_pct="80")},
    )
    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "invalid_manual_state", detail
    assert detail["message"] == MANUAL_MESSAGE, detail
    lines = detail["errors"]
    assert any(line.startswith("builders_total:") for line in lines), lines
    assert BUILDERS_LINE in lines, lines


# ------------------------------------------------------------------------ still accepted (200)


def test_a_valid_gold_pass_and_null_are_still_accepted(village: tuple[TestClient, str]) -> None:
    api, village_id = village
    answer = ok(put(api, village_id, {"builders_total": 1, "gold_pass": good()}))
    assert answer["gold_pass"] == good(), answer
    answer = ok(put(api, village_id, {"builders_total": 1, "gold_pass": None}))
    assert answer["gold_pass"] is None, answer
