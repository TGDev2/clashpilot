"""Acceptance tests for T19: the "after" measure, the before/after report and the final README.

SPEC section 4.6 and ADR-T4.

Frozen with the task. They only read files of the repository and drive the bench through its
command line (`node scripts/bench.mjs <command>` from the repository root): `compare`, `report
--check`, `report` into the pytest temp folder and `experiments --check`. None of them measures
anything (pytest stops a test at 20 s). Every `report` call that writes passes `--out` and
`--explanations` inside the temp folder, so the committed report is never touched.

Guarantees (task contract):

- `docs/bench/after.json` is a `planbench/1` measure with `commit`, the ten scenarios, every
  registered engine, the fingerprint of `docs/bench/before.json` for each scenario, and entries
  that are `ok` or carry a non-empty error message; its `maintainability` section is complete and
  `verify_seconds` is a measured number.
- `report --check` exits 0; `docs/bench/RAPPORT.md` sets before and after side by side
  (performance, planning quality, maintainability), lists in « Régressions » every worse measure
  (or « Aucune ») and the kept and abandoned experiments with their reason; `experiments --check`
  exits 0.
- Every `degraded` element of `compare before after` has an entry of `docs/bench/explanations.json`
  (same `scenario`, `engine`, `metric`, a non-empty `explanation`), and « Régressions » never says
  « Sans explication ».
- The README has a section « Mesures avant/après » (link to the report, the command that replays
  the bench, the one that regenerates the report, at most three figures per family, taken from the
  report), mentions no removed setting, screen or route, and describes the storage prerequisite, the
  Gold Pass and the backup copy of the database.

Readings fixed here (the task text leaves them open):

- A report section is a Markdown heading whose title starts with the section name; its body runs to
  the next heading of the same or a higher level; a scenario is a `###` heading inside it. A table
  is the lines that start with `|`. In « Performance » a row is
  `| engine | before | after | ratio |`,
  in « Qualité de planification » `| engine | measure | before | after | gap |`, in
  « Maintenabilité » `| group.key | before | after | gap |`; a null value is the dash `—`. Only the
  pairs that are `ok` on both sides are read.
- « Régressions »: one list line per worse measure holding its scenario, engine, metric and both
  values; for a degraded element of `compare` that is its own four fields, for a maintainability
  measure the scenario `maintainability`, the group as engine and the key as metric (files, loc,
  functions, complexities: larger after is worse; `verify_seconds`: worse at double or more). With
  none, the body is the word « Aucune ».
- An experiment is kept when its file says `kept: true`; its heading `### <id> — <title>` stands in
  « Expériences gardées » or « Expériences abandonnées » accordingly and its reason is its `notes`.
- README sections are cut like the report's. « Mesures avant/après » is matched without accent or
  case. The replay command is a line holding `npm run bench` and not `report`; the regeneration
  command is a line holding `bench` and `report`. A family is named by the word « performance »,
  « qualité » or « maintenabilité »; the figures of a family are the numbers (outside code spans)
  of the list items, paragraphs and table rows that name it (a block under a sub-heading that names
  it counts too); there are one to three of them and each stands as a whole number in the report
  (a decimal comma is read as a point). Whether a figure is a gain or not is for the human review.
- « Removed » (settings, screens and routes of the resource work, ADR-T1): any word starting with
  `farm`, the paths `/forecast`, `/farm-rate`, `/ressources`, « page Ressources », « prévision de
  stock » and « murs recommandés ». The section « Ce que ClashPilot ne gère plus : les
  ressources », which the frozen sweep test of T11 requires, is the only place allowed to name
  them. A path written between backticks in the README must also be a route of the application
  (a path of the single-page app or of `/openapi.json`, or the start of one).
- « Storage prerequisite »: one paragraph holding « stockage », « capacité » and « prérequis ».
  « Gold Pass »: one paragraph holding « Pass or » and « durée ». « Backup copy »: one paragraph
  holding `clashpilot.before-0012_drop_resources.db` and « copie ».

The helpers that decide something are checked on what exists already (the README, the app routes,
the report that `report` writes from `before.json` against itself) by the last tests of the file.
"""

from __future__ import annotations

import importlib
import json
import re
import subprocess
import sys
import unicodedata
from pathlib import Path
from typing import Any

from clashpilot.api.app import create_app
from clashpilot.settings import Settings

ROOT = Path(__file__).resolve().parents[3]
BACKEND = ROOT / "backend"
BENCH = ROOT / "scripts" / "bench.mjs"
BENCH_DIR = ROOT / "docs" / "bench"
BEFORE = BENCH_DIR / "before.json"
AFTER = BENCH_DIR / "after.json"
REPORT = BENCH_DIR / "RAPPORT.md"
EXPLANATIONS = BENCH_DIR / "explanations.json"
EXPERIMENTS = BENCH_DIR / "experiments"
README = ROOT / "README.md"
APP = ROOT / "frontend" / "src" / "App.tsx"

FORMAT = "planbench/1"
COMMIT = re.compile(r"[0-9a-f]{7,40}")
SIZE_KEYS = ("files", "loc", "functions", "complexity_sum", "complexity_max")
GROUPS = ("engine", "backend", "frontend")
TEST_KEYS = ("backend_files", "backend_tests", "frontend_files")
DASH = "—"
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
NO_LONGER = "ce que clashpilot ne gere plus"
REMOVED = (
    r"\bfarm",
    r"/forecast",
    r"/farm-rate",
    r"/ressources",
    r"\bpage ressources",
    r"\bprevisions? de stock",
    r"murs recommandes",
)
FAMILIES = ("performance", "qualite", "maintenabilite")


# --------------------------------------------------------------------------- command line


def bench(*arguments: str | Path) -> subprocess.CompletedProcess[str]:
    assert BENCH.is_file(), "scripts/bench.mjs is missing"
    return subprocess.run(
        ["node", str(BENCH), *(str(argument) for argument in arguments)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=18,
        check=False,
    )


def described(result: subprocess.CompletedProcess[str]) -> str:
    return f"exit {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def plain(text: str) -> str:
    """Lower case, no accent, straight apostrophes."""
    text = text.replace(chr(0x2019), "'").replace(chr(0x2018), "'")
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


# --------------------------------------------------------------------------- the measures


def before_measure() -> dict[str, Any]:
    data = read_json(BEFORE)
    assert isinstance(data, dict)
    return data


def after_measure() -> dict[str, Any]:
    assert AFTER.is_file(), "docs/bench/after.json does not exist: the « after » measure is missing"
    data = read_json(AFTER)
    assert isinstance(data, dict), "docs/bench/after.json is not a JSON object"
    return data


def scenario_ids() -> tuple[str, ...]:
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    ids = importlib.import_module("planbench.scenarios").SCENARIO_IDS
    assert len(ids) == 10, ids
    return tuple(ids)


def registered_engines() -> list[str]:
    import clashpilot.planning  # noqa: F401  (registers the engines)
    from clashpilot.planning.registry import PLANNERS

    return sorted(PLANNERS)


def known_commit(sha: str) -> bool:
    result = subprocess.run(
        ["git", "cat-file", "-e", f"{sha}^{{commit}}"],
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def before_fingerprint(scenario_id: str) -> str:
    engines = before_measure()["scenarios"][scenario_id]["engines"]
    found = {e["fingerprint"] for e in engines.values() if "fingerprint" in e}
    assert len(found) == 1, f"before.json holds {len(found)} fingerprints for {scenario_id}"
    return str(found.pop())


def test_after_measure_covers_ten_scenarios_and_every_registered_engine() -> None:
    data = after_measure()
    assert data.get("format") == FORMAT
    commit = data.get("commit")
    assert isinstance(commit, str) and COMMIT.fullmatch(commit), commit
    assert known_commit(commit), f"commit {commit} is not in the repository"
    ids = scenario_ids()
    assert set(data["scenarios"]) == set(ids)
    engines = set(registered_engines())
    for scenario_id in ids:
        found = data["scenarios"][scenario_id]["engines"]
        assert set(found) == engines, (scenario_id, sorted(found), sorted(engines))
        expected = before_fingerprint(scenario_id)
        for engine, value in found.items():
            assert value.get("status") in ("ok", "error"), (scenario_id, engine, value)
            if value["status"] == "ok":
                assert value.get("fingerprint") == expected, (scenario_id, engine)
            else:
                message = value.get("message")
                assert isinstance(message, str) and message.strip(), (scenario_id, engine)
                assert value.get("fingerprint", expected) == expected, (scenario_id, engine)


def test_after_measure_holds_the_complete_maintainability_with_a_measured_verify_time() -> None:
    size = after_measure().get("maintainability")
    assert isinstance(size, dict), "maintainability is missing from after.json"
    old = before_measure()["maintainability"]
    assert set(old) <= set(size), f"after.json lacks {sorted(set(old) - set(size))}"
    for group in ("engine", "backend"):
        assert all(isinstance(size[group].get(key), int) for key in SIZE_KEYS), size[group]
        assert size[group]["files"] > 0 and size[group]["functions"] > 0, group
    assert all(isinstance(size["frontend"].get(key), int) for key in ("files", "loc"))
    assert all(isinstance(size["tests"].get(key), int) for key in TEST_KEYS), size["tests"]
    seconds = size.get("verify_seconds")
    assert is_number(seconds) and seconds > 0, f"verify_seconds is not measured: {seconds!r}"


# --------------------------------------------------------------------------- the report file


def test_report_check_passes() -> None:
    assert REPORT.is_file(), "docs/bench/RAPPORT.md does not exist: the report is not generated"
    result = bench("report", "--check")
    assert result.returncode == 0, described(result)


def report_text() -> str:
    assert REPORT.is_file(), "docs/bench/RAPPORT.md does not exist: the report is not generated"
    return REPORT.read_bytes().decode("utf-8").replace("\r\n", "\n")


def blocks(lines: list[str], level: int) -> list[tuple[str, list[str]]]:
    """(title, body) of the headings of exactly `level`; a body runs to the next heading of the
    same or a higher level."""
    found: list[tuple[str, list[str]]] = []
    current: list[str] | None = None
    for line in lines:
        heading = HEADING.match(line)
        if heading is not None and len(heading.group(1)) <= level:
            current = None
            if len(heading.group(1)) == level:
                current = []
                found.append((heading.group(2), current))
            continue
        if current is not None:
            current.append(line)
    return found


def section(markdown: str, name: str, level: int = 2) -> list[str]:
    found = [body for title, body in blocks(markdown.splitlines(), level) if title.startswith(name)]
    assert found, (
        f"no section «{name}»; headings: {[t for t, _ in blocks(markdown.splitlines(), level)]}"
    )
    return found[0]


def rows(lines: list[str]) -> list[list[str]]:
    """The cells of each table row (the header included, the separator left out)."""
    found = []
    for line in lines:
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if all(re.fullmatch(r":?-+:?", cell) for cell in cells):
            continue
        found.append(cells)
    return found


def cell_is(cell: str, value: Any) -> bool:
    if value is None:
        return cell == DASH
    if not is_number(value):
        return cell == str(value)
    try:
        return abs(float(cell) - float(value)) <= 5e-7
    except ValueError:
        return False


def usable(entry: dict[str, Any] | None) -> bool:
    return entry is not None and entry.get("status") == "ok"


def side_by_side_problems(
    markdown: str, before: dict[str, Any], after: dict[str, Any]
) -> list[str]:
    """What keeps the report from setting the two measures side by side."""
    problems: list[str] = []
    for name in ("Performance", "Qualité de planification"):
        scenarios = dict(blocks(section(markdown, name), 3))
        for scenario_id, content in after["scenarios"].items():
            table = rows(scenarios.get(scenario_id, []))
            if not table or not {"Avant", "Après"} <= set(table[0]):
                problems.append(f"{name}: no Avant/Après table for {scenario_id}")
                continue
            for engine, entry in content["engines"].items():
                old = before["scenarios"].get(scenario_id, {}).get("engines", {}).get(engine)
                if not (usable(old) and usable(entry)):
                    continue
                mine = [row for row in table[1:] if row[0] == engine]
                if not mine:
                    problems.append(f"{name}: no row for {scenario_id} {engine}")
                    continue
                problems += _row_problems(name, scenario_id, engine, mine, old, entry)
    problems += _size_problems(markdown, before, after)
    return problems


def _row_problems(
    name: str,
    scenario_id: str,
    engine: str,
    mine: list[list[str]],
    old: dict[str, Any],
    new: dict[str, Any],
) -> list[str]:
    where = f"{name}: {scenario_id} {engine}"
    if name == "Performance":
        row = mine[0]
        good = (
            len(row) >= 3
            and cell_is(row[1], old["seconds"]["median"])
            and cell_is(row[2], new["seconds"]["median"])
        )
        return [] if good else [f"{where} does not show both medians: {row}"]
    wanted = {
        key: (old["quality"][key], new["quality"][key])
        for key in ("planned", "goal_finish_s", "sleep_ends", "logins_per_day")
    }
    for lane, idle in old["quality"]["idle_s"].items():
        if lane in new["quality"]["idle_s"]:
            wanted[f"idle_s.{lane}"] = (idle, new["quality"]["idle_s"][lane])
    by_metric = {row[1]: row for row in mine if len(row) >= 4}
    found = []
    for metric, (first, second) in wanted.items():
        row = by_metric.get(metric)
        if row is None or not (cell_is(row[2], first) and cell_is(row[3], second)):
            found.append(f"{where} does not show {metric} before and after: {row}")
    return found


def _size_problems(markdown: str, before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    table = rows(section(markdown, "Maintenabilité"))
    if not table or not {"Avant", "Après"} <= set(table[0]):
        return ["Maintenabilité: no Avant/Après table"]
    found = []
    pairs = [
        (
            f"{group}.{key}",
            before["maintainability"][group][key],
            after["maintainability"][group][key],
        )
        for group in GROUPS
        for key in SIZE_KEYS
        if key in before["maintainability"].get(group, {})
        and key in after["maintainability"].get(group, {})
    ]
    pairs.append(
        (
            "verify.verify_seconds",
            before["maintainability"]["verify_seconds"],
            after["maintainability"]["verify_seconds"],
        )
    )
    for metric, first, second in pairs:
        row = next((r for r in table[1:] if r[0] == metric), None)
        if row is None or not (
            len(row) >= 3 and cell_is(row[1], first) and cell_is(row[2], second)
        ):
            found.append(f"Maintenabilité does not show {metric} before and after: {row}")
    return found


def test_report_sets_before_and_after_side_by_side() -> None:
    problems = side_by_side_problems(report_text(), before_measure(), after_measure())
    assert problems == [], "\n".join(problems)


# --------------------------------------------------------------------------- regressions


def compare_result(before: Path, after: Path) -> dict[str, Any]:
    assert before.is_file() and after.is_file(), f"{before.name} or {after.name} does not exist"
    result = bench("compare", before, after, "--json")
    assert result.returncode == 0, described(result)
    data = json.loads(result.stdout)
    assert isinstance(data, dict) and isinstance(data.get("degraded"), list), described(result)
    return data


def size_regressions(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    """The maintainability measures worse after than before (larger; the verify time at double)."""
    found = []
    old, new = before["maintainability"], after["maintainability"]
    for group in GROUPS:
        for key in SIZE_KEYS:
            if (
                key in old.get(group, {})
                and key in new.get(group, {})
                and new[group][key] > old[group][key]
            ):
                found.append(
                    {
                        "scenario": "maintainability",
                        "engine": group,
                        "metric": key,
                        "before": old[group][key],
                        "after": new[group][key],
                    }
                )
    first, second = old.get("verify_seconds"), new.get("verify_seconds")
    if is_number(first) and is_number(second) and first > 0 and second >= 2 * first:
        found.append(
            {
                "scenario": "maintainability",
                "engine": "verify",
                "metric": "verify_seconds",
                "before": first,
                "after": second,
            }
        )
    return found


def regression_lines(markdown: str) -> list[str]:
    return [line for line in section(markdown, "Régressions") if line.lstrip().startswith("- ")]


def regression_problems(markdown: str, expected: list[dict[str, Any]]) -> list[str]:
    body = [line for line in section(markdown, "Régressions") if line.strip()]
    if not expected:
        return [] if body == ["Aucune"] else [f"no regression expected, the section says {body}"]
    lines = regression_lines(markdown)
    problems = []
    for item in expected:
        mine = [
            line
            for line in lines
            if all(str(item[key]) in line for key in ("scenario", "engine", "metric"))
        ]
        if not mine:
            problems.append(f"no line for {item['scenario']} {item['engine']} {item['metric']}")
        elif not any(_has_values(line, item) for line in mine):
            problems.append(f"the line of {item['scenario']} {item['engine']} lacks its values")
    return problems


def _has_values(line: str, item: dict[str, Any]) -> bool:
    numbers = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", line.split(item["metric"], 1)[-1])]
    return all(
        value is None or any(abs(n - float(value)) <= 5e-7 for n in numbers)
        for value in (item["before"], item["after"])
        if is_number(value) or value is None
    )


def test_report_lists_every_worse_measure_or_says_none() -> None:
    markdown = report_text()
    before, after = before_measure(), after_measure()
    degraded = compare_result(BEFORE, AFTER)["degraded"]
    expected = [*degraded, *size_regressions(before, after)]
    problems = regression_problems(markdown, expected)
    assert problems == [], "\n".join(problems)


# --------------------------------------------------------------------------- experiments


def experiment_docs() -> list[dict[str, Any]]:
    docs = [read_json(path) for path in sorted(EXPERIMENTS.glob("*.json"))]
    assert docs, "docs/bench/experiments holds no experiment"
    return docs


def experiment_problems(markdown: str, docs: list[dict[str, Any]]) -> list[str]:
    kept = "\n".join(section(markdown, "Expériences gardées"))
    dropped = "\n".join(section(markdown, "Expériences abandonnées"))
    problems = []
    for doc in docs:
        heading = f"### {doc['id']} — {doc['title']}"
        inside, outside = (kept, dropped) if doc["kept"] is True else (dropped, kept)
        where = "gardées" if doc["kept"] is True else "abandonnées"
        if heading not in inside:
            problems.append(f"{doc['id']} is not listed in « Expériences {where} »")
        elif heading in outside:
            problems.append(f"{doc['id']} is listed in both experiment sections")
        reason = str(doc.get("notes", "")).strip()
        if not reason:
            problems.append(f"{doc['id']} has no reason (`notes`) to report")
        elif reason not in inside:
            problems.append(f"the reason of {doc['id']} is missing from the report")
    return problems


def test_report_lists_kept_and_abandoned_experiments_with_their_reason() -> None:
    problems = experiment_problems(report_text(), experiment_docs())
    assert problems == [], "\n".join(problems)
    result = bench("experiments", "--check")
    assert result.returncode == 0, described(result)


# --------------------------------------------------------------------------- explanations


def explanation_problems(
    degraded: list[dict[str, Any]], explanations: Any, markdown: str
) -> list[str]:
    problems = []
    if not isinstance(explanations, list):
        return ["explanations.json is not a list"]
    for item in degraded:
        mine = [
            e
            for e in explanations
            if isinstance(e, dict)
            and all(e.get(key) == item[key] for key in ("scenario", "engine", "metric"))
        ]
        texts = [e.get("explanation") for e in mine]
        if not any(isinstance(t, str) and t.strip() for t in texts):
            problems.append(
                f"no explanation for {item['scenario']} {item['engine']} {item['metric']}"
            )
    if any("Sans explication" in line for line in section(markdown, "Régressions")):
        problems.append("the section « Régressions » says « Sans explication »")
    return problems


def test_every_degraded_measure_has_an_explanation() -> None:
    assert EXPLANATIONS.is_file(), "docs/bench/explanations.json does not exist"
    degraded = compare_result(BEFORE, AFTER)["degraded"]
    problems = explanation_problems(degraded, read_json(EXPLANATIONS), report_text())
    assert problems == [], "\n".join(problems)


# --------------------------------------------------------------------------- the README


def readme_text() -> str:
    return README.read_text(encoding="utf-8").replace("\r\n", "\n")


def readme_section(name: str, text: str | None = None) -> list[str]:
    """The body of the section whose title starts with `name` (accent and case ignored)."""
    lines = (readme_text() if text is None else text).splitlines()
    for level in range(1, 7):
        for title, body in blocks(lines, level):
            if plain(title).startswith(plain(name)):
                return body
    raise AssertionError(f"README.md has no section « {name} »")


def paragraphs(lines: list[str]) -> list[str]:
    found: list[str] = []
    current: list[str] = []
    for line in lines:
        if line.strip():
            current.append(line)
        elif current:
            found.append("\n".join(current))
            current = []
    if current:
        found.append("\n".join(current))
    return found


def without_code(text: str) -> str:
    return re.sub(r"```.*?```|`[^`]*`", " ", text, flags=re.DOTALL)


def list_blocks(lines: list[str]) -> list[tuple[str, str]]:
    """(owner family or "", text) of each list item, paragraph and table row of a section; a block
    under a sub-heading that names a family belongs to it."""
    found: list[tuple[str, str]] = []
    owner = ""
    current: list[str] = []

    def close() -> None:
        if current:
            found.append((owner, "\n".join(current)))
            current.clear()

    for line in lines:
        heading = HEADING.match(line)
        if heading is not None:
            close()
            named = [f for f in FAMILIES if f in plain(heading.group(2))]
            owner = named[0] if named else ""
        elif not line.strip():
            close()
        elif re.match(r"\s*([-*]|\d+\.)\s", line) or line.startswith("|"):
            close()
            current.append(line)
        else:
            current.append(line)
    close()
    return found


def figures(text: str) -> list[str]:
    return [n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)?", without_code(text))]


def readme_summary_problems(lines: list[str], report: str) -> list[str]:
    body = "\n".join(lines)
    problems = []
    if "docs/bench/RAPPORT.md" not in body:
        problems.append("the section does not point to docs/bench/RAPPORT.md")
    code = [line for line in lines if "bench" in line]
    if not any("npm run bench" in line and "report" not in line for line in code):
        problems.append("the section gives no line with the replay command `npm run bench`")
    if not any(
        "report" in line and ("npm run bench" in line or "bench.mjs" in line) for line in code
    ):
        problems.append("the section gives no command that regenerates the report")
    owned: dict[str, list[str]] = {family: [] for family in FAMILIES}
    for owner, text in list_blocks(lines):
        for family in FAMILIES:
            if family in plain(text) or owner == family:
                owned[family].append(text)
    for family, texts in owned.items():
        numbers = [n for text in texts for n in figures(text)]
        if not texts:
            problems.append(f"the section does not name the family « {family} »")
        elif not 1 <= len(numbers) <= 3:
            problems.append(f"« {family} » carries {len(numbers)} figures, one to three expected")
        for number in numbers:
            if not re.search(rf"(?<![\d.,]){re.escape(number)}(?!\d)", report):
                problems.append(f"the figure {number} of « {family} » is not in the report")
    return problems


def test_readme_summarises_the_before_after_measures_with_the_report_values() -> None:
    lines = readme_section("Mesures avant/après")
    assert REPORT.is_file(), "docs/bench/RAPPORT.md does not exist: the report is not generated"
    problems = readme_summary_problems(lines, report_text())
    assert problems == [], "\n".join(problems)


def removed_mentions(text: str) -> list[str]:
    """What the text names among the removed settings, screens and routes."""
    low = plain(text)
    return [pattern for pattern in REMOVED if re.search(pattern, low)]


def app_routes(tmp_path: Path) -> set[str]:
    spa = re.findall(r'path="([^"*]+)"', APP.read_text(encoding="utf-8"))
    routes = {"/" + path.strip("/") for path in spa}
    settings = Settings(data_dir=tmp_path, frontend_dist=tmp_path / "no-dist")
    routes |= set(create_app(settings, clock=lambda: 1_795_766_400).openapi()["paths"])
    return routes


def unknown_paths(text: str, routes: set[str]) -> list[str]:
    tokens = re.findall(r"`(/[A-Za-z][\w\-/{}:.]*)`", text)
    return [
        t for t in tokens if not any(r == t or r.startswith(t.rstrip("/") + "/") for r in routes)
    ]


def readme_without_removed_section() -> str:
    """The README without the section that the sweep test of T11 requires to name them."""
    kept: list[str] = []
    skipping = 0
    for line in readme_text().splitlines():
        heading = HEADING.match(line)
        if heading is not None:
            level = len(heading.group(1))
            if skipping and level <= skipping:
                skipping = 0
            if not skipping and plain(heading.group(2)).startswith(NO_LONGER):
                skipping = level
        if not skipping:
            kept.append(line)
    return "\n".join(kept)


def test_readme_mentions_no_removed_setting_screen_or_route(tmp_path: Path) -> None:
    text = readme_without_removed_section()
    assert removed_mentions(text) == [], removed_mentions(text)
    assert unknown_paths(text, app_routes(tmp_path)) == []


def test_readme_describes_the_storage_prerequisite_the_gold_pass_and_the_backup_copy() -> None:
    texts = [plain(p) for p in paragraphs(readme_text().splitlines())]
    storage = [t for t in texts if all(w in t for w in ("stockage", "capacite", "prerequis"))]
    assert storage, "no README paragraph describes the storage prerequisite (stockage, capacité)"
    gold = [t for t in texts if "pass or" in t and "duree" in t]
    assert gold, "no README paragraph describes the Gold Pass (Pass or, durée)"
    backup = [t for t in texts if "clashpilot.before-0012_drop_resources.db" in t and "copie" in t]
    assert backup, "no README paragraph describes the backup copy of the database"


# --------------------------------------------------------------------------- the helpers


def test_witness_the_readers_see_the_existing_readme_and_routes(tmp_path: Path) -> None:
    sections = [plain(t) for t, _ in blocks(readme_text().splitlines(), 2)]
    assert "installation" in sections and any(s.startswith(NO_LONGER) for s in sections)
    assert any(
        "pass or" in p and "duree" in p for p in map(plain, paragraphs(readme_text().splitlines()))
    )
    routes = app_routes(tmp_path)
    assert {"/hdv", "/reglages", "/api/villages/{village_id}/plans"} <= routes
    assert unknown_paths("voir `/hdv` et `/api`", routes) == []
    assert unknown_paths("voir `/ressources`", routes) == ["/ressources"]
    assert removed_mentions("La page Ressources et le mode de farm") != []
    assert removed_mentions("la page **Importer** et la saisie manuelle") == []
    assert NO_LONGER not in plain(readme_without_removed_section())
    assert NO_LONGER in plain(readme_text())
    assert figures("`docs/bench` 12 s, x0,41 et 3 passes") == ["12", "0.41", "3"]


def test_witness_the_report_readers_read_the_report_the_bench_writes(tmp_path: Path) -> None:
    before = BENCH_DIR / "before.json"
    worse = json.loads(before.read_text(encoding="utf-8"))
    worse["scenarios"]["home-small-strict"]["engines"]["rollout"]["quality"]["goal_finish_s"] += 60
    worse["scenarios"]["home-small-strict"]["engines"]["rollout"]["quality"]["sleep_ends"] += 1
    worse["maintainability"]["engine"]["loc"] += 5
    after = tmp_path / "after.json"
    after.write_text(json.dumps(worse), encoding="utf-8")
    note = [
        {
            "scenario": "home-small-strict",
            "engine": "rollout",
            "metric": "goal_finish_s",
            "explanation": "x",
        },
    ]
    notes = tmp_path / "explanations.json"
    notes.write_text(json.dumps(note), encoding="utf-8")
    out = tmp_path / "RAPPORT.md"
    result = bench(
        "report", "--before", before, "--after", after, "--experiments", EXPERIMENTS,
        "--out", out, "--explanations", notes,
    )  # fmt: skip
    assert result.returncode == 0, described(result)
    markdown = out.read_text(encoding="utf-8")
    assert side_by_side_problems(markdown, before_measure(), worse) == []
    degraded = compare_result(before, after)["degraded"]
    found = {(i["scenario"], i["engine"], i["metric"]) for i in degraded}
    assert {("home-small-strict", "rollout", "goal_finish_s")} <= found
    expected = [*degraded, *size_regressions(before_measure(), worse)]
    assert regression_problems(markdown, expected) == []
    assert regression_problems(markdown, [*expected, {**expected[0], "metric": "planned"}]) != []
    assert experiment_problems(markdown, experiment_docs()) == []
    unexplained = explanation_problems(degraded, note, markdown)
    assert any("sleep_ends" in p for p in unexplained) and any(
        "Sans explication" in p for p in unexplained
    )
    assert not any("goal_finish_s" in p for p in unexplained)
    calm = bench(
        "report", "--before", before, "--after", before, "--experiments", EXPERIMENTS,
        "--out", tmp_path / "calm.md", "--explanations", tmp_path / "none.json",
    )  # fmt: skip
    assert calm.returncode == 0, described(calm)
    assert regression_problems((tmp_path / "calm.md").read_text(encoding="utf-8"), []) == []
