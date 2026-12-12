"""Acceptance tests for T11: the final economy sweep and the README. Frozen with the task.

Guarantees:

- Sweep rule of SPEC 6: in `backend/src/clashpilot/` (the SQL migrations of
  `storage/migrations/*.sql` aside, they are the history of the database) and in `frontend/src/`
  (test files aside), none of these words appears: `farm`, `farmed`, `farmer`, `farme`, `rune`,
  `runes`, `spill`, `income`, `ledger`, `forecast`, `purchase`, `purchases`, `stock`, `stocks`,
  `payment`, `payments`, `funds`, `fundable`, `affordable`, `revenu`, `revenus`, `débordement`;
  nor any of these sequences: `on_demand`, `storage_override`, `cost_pct`, `effective_cost`,
  `cap_exceeded`, `wall_sink`, `remaining_cost`, `resources_corrected`, `resource_model`,
  `manual_history`.
- The words `cost` and `costs` appear only in `backend/src/clashpilot/gamedata/pack.py`,
  `gamedata/builder.py`, `storage/packs.py`, `api/routers/gamedata.py`, `planning/storage.py`,
  the SQL migrations, `frontend/src/pages/LevelSheet.tsx`, `frontend/src/pages/ItemLevels.tsx`,
  `frontend/src/i18n/fr.ts`, `frontend/src/lib/format.ts` and `frontend/src/api/schema.d.ts`.
- The same forbidden words and sequences no longer appear in `backend/tests/`,
  `frontend/src/**/*.test.*`, `e2e/` and `backend/planbench/`, except in these files, named one by
  one in `NAMED_EXCEPTIONS`: this sweep test; the migration test of T10
  (`test_resource_data_migration_acceptance.py`); the acceptance tests written during this work
  that check a refusal or an absence, those of T05 to T09 (`test_forecast_removed_acceptance.py`,
  `NoResourcesPage.acceptance.test.tsx`, `test_plan_without_resources_acceptance.py`,
  `NoFarmMode.acceptance.test.tsx`, `test_economy_events_removed_acceptance.py`,
  `NoEconomyAdvisor.acceptance.test.tsx`, `test_time_only_engine_acceptance.py`,
  `test_manual_state_time_only_acceptance.py`, `ManualTimeOnly.acceptance.test.tsx`) and the bench
  test of T01 (`test_planning_bench_acceptance.py`), the before/after report test of the last
  task (`test_before_after_report_acceptance.py`); and the pack data of the fixtures (`cost`,
  `storage` rows, ignored rules).
- The README has no section « Mode « je farme ce qu'il faut » » and carries a section « Ce que
  ClashPilot ne gère plus : les ressources » that says: the plan no longer delays an upgrade for
  lack of resources; walls, which take no time, leave the plan; no stock forecast and no « à
  farmer avant » any more; runes leave the advisor; events and the Gold Pass carry durations
  only; the cost stays readable in the sheet of a level.
- The README describes the backup copy of the database (`clashpilot.before-0012_*.db`, in the
  data folder) and how to restore it by hand.
- `/openapi.json` holds none of the forbidden words nor sequences, and
  `node scripts/gen-api.mjs --check` passes.

Readings fixed here:

- Sweep rule (SPEC 6): a text is split into words on any non-alphanumeric character, on `_` and on
  case changes (`stockTimeline` gives `stock`, `timeline`; `HTTPServer` gives `http`, `server`),
  case ignored. A forbidden word is a whole word of that split (`stock` is not `stockage` nor
  `storage`, `rune` is not `prune`); a forbidden sequence is consecutive words. `split_words` is
  written once, below, and checked on those three words first.
- Every text file of a scope is read (any file that is not binary; `__pycache__`, `node_modules`,
  `dist`, the Playwright output folders and the virtual environment aside). A file that cannot be
  read as UTF-8 is binary and skipped. `docs/audit/` and `docs/bench/before.json` are outside
  every scope.
- "test files" of `frontend/src` are the files whose name holds `.test.`.
- The fixtures exception reads « the pack data of the fixtures (ignored rules) »: a JSON pack file
  of `backend/tests/fixtures/packs/` or `e2e/fixtures/` (`pack` in its name) may spell the words
  `rune` and `runes` (an item rule the engine ignores, such as the key `rune_of_gold`), and no
  other forbidden word.
- README sections are cut at their headings (`#` lines): a section runs to the next heading of the
  same or a higher level. The six statements are read with accents, case and apostrophes ignored,
  one statement per fragment (a line or a sentence, cut on newline, `.` and `;`): the plan no
  longer delays (`retard`, `ressource`); walls (`rempart`, `duree`, `plan`); no forecast
  (`prevision`, `stock`, `farmer`); runes (`rune`, `conseiller`); events and the Gold Pass
  (`evenement`, `pass or`, `duree`); the cost (`cout`, `fiche`, `niveau`). The backup description
  is the README section that spells `clashpilot.before-0012_`; it names the data folder
  (`dossier de données`, `data_dir` or `CLASHPILOT_DATA_DIR`) and a way back (`restaur`,
  `remplac` or `recopi`).
- `/openapi.json` is read from the app (`create_app`, a fresh data folder), and its whole text is
  swept with the same rule; the generated types are checked by running the script.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unicodedata
from collections.abc import Iterator, Sequence
from functools import cache
from pathlib import Path

from fastapi.testclient import TestClient

from clashpilot.api.app import create_app
from clashpilot.settings import Settings

ROOT = Path(__file__).resolve().parents[3]
BACKEND_SRC = ROOT / "backend" / "src" / "clashpilot"
MIGRATIONS = BACKEND_SRC / "storage" / "migrations"
FRONTEND_SRC = ROOT / "frontend" / "src"
README = ROOT / "README.md"

FORBIDDEN_WORDS = frozenset(
    {
        "farm",
        "farmed",
        "farmer",
        "farme",
        "rune",
        "runes",
        "spill",
        "income",
        "ledger",
        "forecast",
        "purchase",
        "purchases",
        "stock",
        "stocks",
        "payment",
        "payments",
        "funds",
        "fundable",
        "affordable",
        "revenu",
        "revenus",
        "débordement",
    }
)
FORBIDDEN_SEQUENCES = (
    ("on", "demand"),
    ("storage", "override"),
    ("cost", "pct"),
    ("effective", "cost"),
    ("cap", "exceeded"),
    ("wall", "sink"),
    ("remaining", "cost"),
    ("resources", "corrected"),
    ("resource", "model"),
    ("manual", "history"),
)
COST_WORDS = frozenset({"cost", "costs"})
COST_FILES = frozenset(
    {
        "backend/src/clashpilot/gamedata/pack.py",
        "backend/src/clashpilot/gamedata/builder.py",
        "backend/src/clashpilot/storage/packs.py",
        "backend/src/clashpilot/api/routers/gamedata.py",
        "backend/src/clashpilot/planning/storage.py",
        "frontend/src/pages/LevelSheet.tsx",
        "frontend/src/pages/ItemLevels.tsx",
        "frontend/src/i18n/fr.ts",
        "frontend/src/lib/format.ts",
        "frontend/src/api/schema.d.ts",
    }
)
# The files that may name the forbidden words (T11 contract): the sweep itself, the migration test
# of T10, the refusal and absence tests of T05 to T09, the bench test of T01.
NAMED_EXCEPTIONS = frozenset(
    {
        "backend/tests/acceptance/test_no_economy_sweep_acceptance.py",
        "backend/tests/acceptance/test_resource_data_migration_acceptance.py",
        "backend/tests/acceptance/test_planning_bench_acceptance.py",
        "backend/tests/acceptance/test_forecast_removed_acceptance.py",
        "frontend/src/acceptance/NoResourcesPage.acceptance.test.tsx",
        "backend/tests/acceptance/test_plan_without_resources_acceptance.py",
        "frontend/src/acceptance/NoFarmMode.acceptance.test.tsx",
        "backend/tests/acceptance/test_economy_events_removed_acceptance.py",
        "frontend/src/acceptance/NoEconomyAdvisor.acceptance.test.tsx",
        "backend/tests/acceptance/test_time_only_engine_acceptance.py",
        "backend/tests/acceptance/test_manual_state_time_only_acceptance.py",
        "frontend/src/acceptance/ManualTimeOnly.acceptance.test.tsx",
        "backend/tests/acceptance/test_before_after_report_acceptance.py",
    }
)
PACK_FIXTURE_FOLDERS = ("backend/tests/fixtures/packs/", "e2e/fixtures/")
PACK_FIXTURE_WORDS = frozenset({"rune", "runes"})

SKIPPED_FOLDERS = frozenset(
    {
        "__pycache__",
        "node_modules",
        "dist",
        "test-results",
        "playwright-report",
        ".venv",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
    }
)
BINARY_SUFFIXES = frozenset(
    {".pyc", ".db", ".sqlite", ".png", ".ico", ".jpg", ".jpeg", ".gif", ".woff", ".woff2", ".zip"}
)


# --------------------------------------------------------------------------- the sweep rule


def _case_parts(chunk: str) -> list[str]:
    parts: list[str] = []
    start = 0
    for index in range(1, len(chunk)):
        previous, char = chunk[index - 1], chunk[index]
        following = chunk[index + 1] if index + 1 < len(chunk) else ""
        lower_to_upper = previous.islower() and char.isupper()
        acronym_end = previous.isupper() and char.isupper() and following.islower()
        if lower_to_upper or acronym_end:
            parts.append(chunk[start:index])
            start = index
    parts.append(chunk[start:])
    return [part.lower() for part in parts if part]


def split_words(text: str) -> list[str]:
    """SPEC 6: words on any non-alphanumeric character, on `_` and on case changes, lower case."""
    words: list[str] = []
    for chunk in re.split(r"[\W_]+", text):
        if chunk:
            words.extend(_case_parts(chunk))
    return words


def has_sequence(words: Sequence[str], sequence: Sequence[str]) -> bool:
    size = len(sequence)
    return any(
        tuple(words[index : index + size]) == tuple(sequence)
        for index in range(len(words) - size + 1)
    )


def forbidden_in(text: str, *, allowed_words: frozenset[str] = frozenset()) -> list[str]:
    words = split_words(text)
    found = sorted((set(words) & FORBIDDEN_WORDS) - allowed_words)
    found += ["_".join(seq) for seq in FORBIDDEN_SEQUENCES if has_sequence(words, seq)]
    return found


# --------------------------------------------------------------------------- the scopes


def _files(base: Path) -> Iterator[Path]:
    for path in sorted(base.rglob("*")):
        if not path.is_file() or SKIPPED_FOLDERS & set(path.relative_to(base).parts):
            continue
        if path.suffix.lower() in BINARY_SUFFIXES:
            continue
        yield path


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None


def _rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


@cache
def scope_texts(name: str) -> dict[str, str]:
    """The text of each file of a scope, by path relative to the repository root."""
    if name == "backend_src":
        bases, keep = [BACKEND_SRC], lambda p: p.suffix != ".sql" or p.parent != MIGRATIONS
    elif name == "frontend_src":
        bases, keep = [FRONTEND_SRC], lambda p: ".test." not in p.name
    elif name == "frontend_tests":
        bases, keep = [FRONTEND_SRC], lambda p: ".test." in p.name
    elif name == "backend_tests":
        bases, keep = [ROOT / "backend" / "tests"], lambda p: True
    elif name == "e2e":
        bases, keep = [ROOT / "e2e"], lambda p: True
    elif name == "planbench":
        bases, keep = [ROOT / "backend" / "planbench"], lambda p: True
    else:
        raise AssertionError(f"unknown scope {name}")
    texts: dict[str, str] = {}
    for base in bases:
        for path in _files(base):
            text = _read(path) if keep(path) else None
            if text is not None:
                texts[_rel(path)] = text
    return texts


def offenders_of(name: str, *, exempt: bool) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for rel, text in scope_texts(name).items():
        allowed: frozenset[str] = frozenset()
        if exempt:
            if rel in NAMED_EXCEPTIONS:
                continue
            if rel.endswith(".json") and rel.startswith(PACK_FIXTURE_FOLDERS) and "pack" in rel:
                allowed = PACK_FIXTURE_WORDS
        words = forbidden_in(text, allowed_words=allowed)
        if words:
            found[rel] = words
    return found


# --------------------------------------------------------------------------- the sweep itself


def test_the_sweep_splits_words_as_spec_6_says() -> None:
    assert split_words("stockTimeline") == ["stock", "timeline"]
    assert split_words("HTTPServer.on_demand") == ["http", "server", "on", "demand"]
    # whole words only: stockage, storage and prune are not stock, stock and rune
    assert forbidden_in("stockage storage prune") == []
    assert forbidden_in("stock") == ["stock"]
    assert forbidden_in("rune") == ["rune"]
    assert forbidden_in("a_stockTimeline, RuneOfGold") == ["rune", "stock"]
    # sequences are consecutive words, in any spelling
    assert forbidden_in("farmMode on_demand") == ["farm", "on_demand"]
    assert forbidden_in("costPct") == ["cost_pct"]
    assert forbidden_in("on and demand") == []
    assert forbidden_in("le débordement des Revenus") == ["débordement", "revenus"]
    # the scopes are read: the witnesses exist today in each of them
    assert "backend/src/clashpilot/planning/storage.py" in scope_texts("backend_src")
    assert "frontend/src/App.tsx" in scope_texts("frontend_src")
    assert "frontend/src/App.test.tsx" in scope_texts("frontend_tests")
    assert "frontend/src/App.tsx" not in scope_texts("frontend_tests")
    assert "frontend/src/App.test.tsx" not in scope_texts("frontend_src")
    assert "backend/tests/acceptance/test_time_only_engine_acceptance.py" in scope_texts(
        "backend_tests"
    )
    assert "e2e/journey.spec.ts" in scope_texts("e2e")
    assert "backend/planbench/adapter.py" in scope_texts("planbench")


def test_the_sql_migrations_are_outside_the_sweep() -> None:
    migrations = sorted(path.name for path in MIGRATIONS.glob("*.sql"))
    assert "0012_drop_resources.sql" in migrations
    assert not [rel for rel in scope_texts("backend_src") if rel.endswith(".sql")], (
        "a SQL file of the backend is swept: only the migrations are outside the sweep"
    )
    history = (MIGRATIONS / "0012_drop_resources.sql").read_text(encoding="utf-8")
    assert forbidden_in(history), "0012 names what it removes: that is why it is outside the sweep"


def test_the_backend_source_names_no_economy() -> None:
    assert offenders_of("backend_src", exempt=False) == {}


def test_the_frontend_source_names_no_economy() -> None:
    assert offenders_of("frontend_src", exempt=False) == {}


def test_the_word_cost_stays_in_the_pack_and_the_level_sheet() -> None:
    texts = {**scope_texts("backend_src"), **scope_texts("frontend_src")}
    naming = {
        rel
        for rel, text in texts.items()
        if COST_WORDS & set(split_words(text)) and rel not in COST_FILES
    }
    assert naming == set()
    # the witnesses: the pack and the storage calculation do name a cost
    for rel in (
        "backend/src/clashpilot/gamedata/pack.py",
        "backend/src/clashpilot/planning/storage.py",
    ):
        assert COST_WORDS & set(split_words(texts[rel])), f"{rel} no longer names a cost"


def test_the_backend_tests_name_no_economy() -> None:
    assert offenders_of("backend_tests", exempt=True) == {}


def test_the_frontend_tests_name_no_economy() -> None:
    assert offenders_of("frontend_tests", exempt=True) == {}


def test_the_e2e_folder_names_no_economy() -> None:
    assert offenders_of("e2e", exempt=True) == {}


def test_the_bench_names_no_economy() -> None:
    assert offenders_of("planbench", exempt=True) == {}


def test_the_named_exceptions_are_the_only_ones() -> None:
    # nothing but the contract's files and the pack data of the fixtures is exempt
    assert len(NAMED_EXCEPTIONS) == 13
    for rel in NAMED_EXCEPTIONS:
        assert rel.startswith(("backend/tests/acceptance/", "frontend/src/acceptance/"))
    pack_fixtures = [
        rel
        for name in ("backend_tests", "e2e")
        for rel in scope_texts(name)
        if rel.endswith(".json") and rel.startswith(PACK_FIXTURE_FOLDERS) and "pack" in rel
    ]
    assert "backend/tests/fixtures/packs/fictional_pack_v1.json" in pack_fixtures
    assert "e2e/fixtures/pack.json" in pack_fixtures
    for rel in pack_fixtures:
        text = scope_texts("backend_tests" if rel.startswith("backend") else "e2e")[rel]
        assert forbidden_in(text, allowed_words=PACK_FIXTURE_WORDS) == [], rel


# --------------------------------------------------------------------------- README


def _plain(text: str) -> str:
    """Lower case, no accent, straight apostrophes."""
    text = text.replace(chr(0x2019), "'").replace(chr(0x2018), "'")
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def readme_sections() -> list[tuple[str, str]]:
    """(heading text, body) of each README section; a body runs to the next heading of a level
    equal or higher (fewer or as many `#`)."""
    lines = README.read_text(encoding="utf-8").splitlines()
    heads = [
        (index, len(match.group(1)), match.group(2).strip())
        for index, line in enumerate(lines)
        if (match := re.match(r"^(#{1,6})\s+(.*)$", line))
    ]
    sections: list[tuple[str, str]] = []
    for position, (index, level, title) in enumerate(heads):
        end = len(lines)
        for next_index, next_level, _ in heads[position + 1 :]:
            if next_level <= level:
                end = next_index
                break
        sections.append((title, "\n".join(lines[index + 1 : end])))
    return sections


def _fragments(body: str) -> list[str]:
    return [_plain(part) for part in re.split(r"[\n.;]", body) if part.strip()]


def _section_named(words: list[str]) -> str | None:
    for title, body in readme_sections():
        if re.findall(r"[a-z0-9]+", _plain(title)) == words:
            return body
    return None


NO_LONGER_HEADING = ["ce", "que", "clashpilot", "ne", "gere", "plus", "les", "ressources"]


def test_the_readme_has_no_farm_mode_section() -> None:
    sections = readme_sections()
    assert any(_plain(title).startswith("installation") for title, _ in sections), (
        "the README sections are read"
    )
    farm = [title for title, _ in sections if "farme" in split_words(title)]
    assert farm == []


def test_the_readme_says_what_clashpilot_no_longer_manages() -> None:
    body = _section_named(NO_LONGER_HEADING)
    assert body is not None, (
        "README.md has no section « Ce que ClashPilot ne gère plus : les ressources »"
    )
    fragments = _fragments(body)
    statements = {
        "the plan no longer delays an upgrade for lack of resources": ("retard", "ressource"),
        "walls, which take no time, leave the plan": ("rempart", "duree", "plan"),
        "no stock forecast and no « à farmer avant »": ("prevision", "stock", "farmer"),
        "runes leave the advisor": ("rune", "conseiller"),
        "events and the Gold Pass carry durations only": ("evenement", "pass or", "duree"),
        "the cost stays readable in the sheet of a level": ("cout", "fiche", "niveau"),
    }
    missing = [
        statement
        for statement, needles in statements.items()
        if not any(all(needle in fragment for needle in needles) for fragment in fragments)
    ]
    assert missing == [], f"the section does not say: {missing}"


def test_the_readme_describes_the_backup_copy_and_how_to_restore_it() -> None:
    holding = [
        body
        for title, body in readme_sections()
        if "clashpilot.before-0012_" in body or "clashpilot.before-0012_" in title
    ]
    assert holding, "README.md never names the copy `clashpilot.before-0012_*.db`"
    plain = _plain(" ".join(holding))
    assert re.search(r"dossier de donnees|data_dir|clashpilot_data_dir", plain), (
        "the backup description does not say where the copy is: the data folder"
    )
    assert re.search(r"restaur|remplac|recopi", plain), (
        "the backup description does not say how to restore the copy by hand"
    )


# --------------------------------------------------------------------------- the API


def test_the_openapi_document_names_no_economy(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, frontend_dist=tmp_path / "no-dist")
    response = TestClient(create_app(settings, clock=lambda: 1_795_766_400)).get("/openapi.json")
    assert response.status_code == 200
    document = response.json()
    assert "/api/villages/{village_id}/plans" in document["paths"], "the document lists the routes"
    assert forbidden_in(json.dumps(document, ensure_ascii=False)) == []


def test_the_generated_api_types_are_up_to_date() -> None:
    node = shutil.which("node")
    assert node, "node is not on the PATH"
    done = subprocess.run(
        [node, "scripts/gen-api.mjs", "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
