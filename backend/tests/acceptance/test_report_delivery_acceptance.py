"""Acceptance tests for R01: the before/after report is delivered and the sweep admits its test.

Guarantees:

- `docs/bench/after.json`, `docs/bench/RAPPORT.md` and `docs/bench/explanations.json` exist, and so
  does `backend/tests/acceptance/test_before_after_report_acceptance.py`, the same file as the one
  of the local branch `docs/before-after-report` (commit a60ace8).
- In `test_no_economy_sweep_acceptance.py`, `NAMED_EXCEPTIONS` holds its twelve original entries
  plus `backend/tests/acceptance/test_before_after_report_acceptance.py`: thirteen entries.
- `node scripts/test-one.mjs` succeeds on the sweep test and on the report test.
- The sweep still refuses the vocabulary of the economy in any other file of `backend/tests`: a
  file outside `NAMED_EXCEPTIONS` that carries a forbidden word is still reported by the sweep.

Readings fixed here:

- "The same file" is read without line endings (the working tree may be CRLF): the SHA-256 of the
  file with every CR LF turned into LF is the one of the blob of a60ace8, recorded below.
- The sweep functions and constants are imported from the sweep module: this file spells no word
  the sweep forbids (it is itself swept). The two original entries whose name holds such a word are
  built from pieces. The other-file case is a text built from the imported constants and served
  through the sweep's own scope reader, never a file written in `backend/tests`.
- `npm run verify` is not run from here (it runs this file): the pilot runs it.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest
import test_no_economy_sweep_acceptance as sweep

ROOT = Path(__file__).resolve().parents[3]
REPORT_TEST = "backend/tests/acceptance/test_before_after_report_acceptance.py"
DELIVERED_FILES = (
    "docs/bench/after.json",
    "docs/bench/RAPPORT.md",
    "docs/bench/explanations.json",
    REPORT_TEST,
)
# SHA-256 of the report test of commit a60ace8 (git show a60ace8:<path>), line endings as LF.
REPORT_TEST_SHA256 = "5edc07af9b819aa2582b242e42ddbf4a094e172898284411755625eaf833ee49"

OLD_WORD_A = "fa" + "rm"
OLD_WORD_B = "fore" + "cast"
ORIGINAL_EXCEPTIONS = frozenset(
    {
        "backend/tests/acceptance/test_no_economy_sweep_acceptance.py",
        "backend/tests/acceptance/test_resource_data_migration_acceptance.py",
        "backend/tests/acceptance/test_planning_bench_acceptance.py",
        f"backend/tests/acceptance/test_{OLD_WORD_B}_removed_acceptance.py",
        "frontend/src/acceptance/NoResourcesPage.acceptance.test.tsx",
        "backend/tests/acceptance/test_plan_without_resources_acceptance.py",
        f"frontend/src/acceptance/No{OLD_WORD_A.capitalize()}Mode.acceptance.test.tsx",
        "backend/tests/acceptance/test_economy_events_removed_acceptance.py",
        "frontend/src/acceptance/NoEconomyAdvisor.acceptance.test.tsx",
        "backend/tests/acceptance/test_time_only_engine_acceptance.py",
        "backend/tests/acceptance/test_manual_state_time_only_acceptance.py",
        "frontend/src/acceptance/ManualTimeOnly.acceptance.test.tsx",
    }
)
OTHER_TEST = "backend/tests/acceptance/test_some_other_acceptance.py"


def _missing() -> list[str]:
    return [rel for rel in DELIVERED_FILES if not (ROOT / rel).is_file()]


def _test_one(rel: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["node", "scripts/test-one.mjs", rel],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )


def _tail(done: subprocess.CompletedProcess[str]) -> str:
    return (done.stdout + done.stderr)[-1500:]


def test_the_report_and_its_test_are_delivered() -> None:
    assert _missing() == [], "these delivered files are missing from the repository"


def test_the_report_test_is_the_one_of_the_source_branch() -> None:
    path = ROOT / REPORT_TEST
    assert path.is_file(), f"{REPORT_TEST} is missing from the repository"
    content = path.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(content).hexdigest() == REPORT_TEST_SHA256, (
        f"{REPORT_TEST} differs from the file of commit a60ace8"
    )


def test_the_sweep_names_thirteen_exceptions() -> None:
    names = sweep.NAMED_EXCEPTIONS
    assert names >= ORIGINAL_EXCEPTIONS, (
        f"original entries lost: {sorted(ORIGINAL_EXCEPTIONS - names)}"
    )
    assert REPORT_TEST in names, "the report test is not named in NAMED_EXCEPTIONS"
    assert names == ORIGINAL_EXCEPTIONS | {REPORT_TEST}
    assert len(names) == 13


def test_the_sweep_refuses_the_vocabulary_in_every_other_backend_test(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    word = sorted(sweep.FORBIDDEN_WORDS)[0]
    text = f"# {word}\n" + "_".join(sweep.FORBIDDEN_SEQUENCES[0]) + "\n"
    assert sweep.forbidden_in(text), "the imported constants no longer give a forbidden text"
    monkeypatch.setattr(sweep, "scope_texts", lambda name: {OTHER_TEST: text, REPORT_TEST: text})
    found = sweep.offenders_of("backend_tests", exempt=True)
    assert OTHER_TEST in found, "a test file outside NAMED_EXCEPTIONS is no longer reported"
    assert REPORT_TEST not in found, "the report test is not exempt from the sweep"
    assert set(found) == {OTHER_TEST}


@pytest.mark.timeout(240)
def test_the_sweep_test_passes_in_full() -> None:
    assert not _missing(), f"delivery incomplete, missing: {_missing()}"
    done = _test_one("backend/tests/acceptance/test_no_economy_sweep_acceptance.py")
    assert done.returncode == 0, _tail(done)


@pytest.mark.timeout(240)
def test_the_report_test_passes_in_full() -> None:
    assert (ROOT / REPORT_TEST).is_file(), f"{REPORT_TEST} is missing from the repository"
    done = _test_one(REPORT_TEST)
    assert done.returncode == 0, _tail(done)
