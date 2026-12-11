"""Acceptance tests for T03: the demonstration server (SPEC section 4.7).

Frozen with the task. `e2e/demo_app.py` is the application on the fictional village of
`e2e/fixtures` with a plan already computed, and `scripts/demo.mjs` (`npm run demo`) launches it.
The tests run in process with `TestClient` on a throwaway data folder and a throwaway
`frontend_dist` holding a minimal `index.html` (`CLASHPILOT_FRONTEND_DIST`): they never build the
frontend and never start a server. `e2e/demo_app.py` is loaded by its path, like uvicorn's
`--app-dir e2e` does. The content of `e2e/fixtures/manual.json` is never read here (it changes
during the work); the manual input is only written back through a body the tests build.

Shapes that the task text leaves open are fixed here:

- The village id is the one the page script writes (guarantee 2); it is also the export's `tag`
  without its `#`, which is how `e2e/journey.spec.ts` names the village.
- "Exactly one fictional village": one row in the `villages` table of the data folder, one pack
  (the one of `e2e/fixtures/pack.json`, active), the schedule of `e2e/fixtures/schedule.json`
  (its time zone), a manual input stored (`updated_at` set) and a plan (`plans/latest` answers 200
  with `assignments`).
- The injected script is any `<script>` that calls `localStorage.setItem("clashpilot.village",
  "<id>")` (single or double quotes), placed before the `<script ... src=...>` of the application.
  The minimal `index.html` of the tests puts the application script in `<head>`, as the Vite build
  does.
- `CLASHPILOT_DEMO_FAIL_MANUAL=1`, read when the application is created or when the route
  answers: the GET answers 500 `{"detail": {"code": str, "message": str}}`; the PUT is not
  affected. The tests set the variable for the whole life of the application they check.
- `node scripts/demo.mjs --dry-run` prints one JSON object (the tests read the first one in the
  output); `--port N` and `--fail-manual` change `port` and `fail_manual`. The printed folder is a
  prospective one: it does not exist after the call, and `data/demo/` is left as it was.
- The deletion scan reads the two files as text and looks for the ten substrings of the contract.

The helpers that decide something are checked on what exists already: the scan finds its ten
substrings in a sample text, and the script reader reads an existing repository file.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[3]
DEMO_APP = ROOT / "e2e" / "demo_app.py"
DEMO_SCRIPT = ROOT / "scripts" / "demo.mjs"
FIXTURES = ROOT / "e2e" / "fixtures"
DEMO_ROOT = ROOT / "data" / "demo"
REAL_DB = ROOT / "data" / "clashpilot.db"

FORBIDDEN = (
    "rmSync",
    "rmdirSync",
    "unlinkSync",
    ".rm(",
    ".rmdir(",
    ".unlink(",
    "rmtree",
    "os.remove",
    "os.unlink",
    "os.rmdir",
)
INDEX_HTML = (
    "<!doctype html>\n"
    '<html lang="fr">\n'
    '  <head>\n    <meta charset="UTF-8" />\n    <title>ClashPilot</title>\n'
    '    <script type="module" crossorigin src="/assets/index-test.js"></script>\n'
    "  </head>\n"
    '  <body>\n    <div id="root"></div>\n  </body>\n</html>\n'
)
SET_ITEM = re.compile(
    r"""localStorage\.setItem\(\s*(["'])clashpilot\.village\1\s*,\s*(["'])([^"']+)\2\s*\)"""
)
APP_SCRIPT = re.compile(r"""<script[^>]*\ssrc=["'][^"']*index-test\.js["']""")


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _load_demo_app() -> ModuleType:
    assert DEMO_APP.is_file(), "e2e/demo_app.py does not exist: the demo server is not implemented"
    spec = importlib.util.spec_from_file_location("demo_app_under_test", DEMO_APP)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _stat_real_db() -> tuple[int, int] | None:
    """Existence and modification time of the user's own database; its content is never read."""
    try:
        status = REAL_DB.stat()
    except FileNotFoundError:
        return None
    return status.st_size, status.st_mtime_ns


@pytest.fixture
def demo_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The environment `scripts/demo.mjs` gives the server, on a fresh data folder."""
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("CLASHPILOT_DATA_DIR", str(data))
    monkeypatch.setenv("CLASHPILOT_FRONTEND_DIST", str(dist))
    monkeypatch.setenv("CLASHPILOT_SOLVER_MAX_TIME_S", "5")
    monkeypatch.setenv("CLASHPILOT_COC_TOKEN", "")
    monkeypatch.delenv("CLASHPILOT_DEMO_FAIL_MANUAL", raising=False)
    return data


@pytest.fixture(scope="module")
def healthy() -> Iterator[tuple[TestClient, Path, tuple[int, int] | None]]:
    """The demo application on an empty folder, without the failure switch."""
    before = _stat_real_db()
    with pytest.MonkeyPatch.context() as patch, tempfile.TemporaryDirectory() as folder:
        base = Path(folder)
        (base / "dist").mkdir()
        (base / "dist" / "index.html").write_text(INDEX_HTML, encoding="utf-8")
        (base / "data").mkdir()
        patch.setenv("CLASHPILOT_DATA_DIR", str(base / "data"))
        patch.setenv("CLASHPILOT_FRONTEND_DIST", str(base / "dist"))
        patch.setenv("CLASHPILOT_SOLVER_MAX_TIME_S", "5")
        patch.setenv("CLASHPILOT_COC_TOKEN", "")
        patch.delenv("CLASHPILOT_DEMO_FAIL_MANUAL", raising=False)
        app = _load_demo_app().create_app()
        with TestClient(app) as client:
            yield client, base / "data", before


def _village_id(client: TestClient) -> str:
    html = client.get("/").text
    found = SET_ITEM.search(html)
    assert found, f"no localStorage.setItem('clashpilot.village', id) in the page: {html!r}"
    return found.group(3)


# ------------------------------------------------------------------ guarantee 1: the application


def test_the_app_holds_exactly_one_fictional_village_and_a_plan(healthy) -> None:
    client, data, _ = healthy
    village = _village_id(client)
    assert village == _fixture("export.json")["tag"].lstrip("#")

    with sqlite3.connect(data / "clashpilot.db") as connection:
        rows = connection.execute("SELECT village_id FROM villages").fetchall()
    assert rows == [(village,)]

    packs = client.get("/api/gamedata/packs")
    assert packs.status_code == 200
    assert [(p["pack_id"], p["active"]) for p in packs.json()] == [
        (_fixture("pack.json")["pack_id"], True)
    ]

    state = client.get(f"/api/villages/{village}/state")
    assert state.status_code == 200

    manual = client.get(f"/api/villages/{village}/manual")
    assert manual.status_code == 200
    assert manual.json()["updated_at"] is not None

    schedule = client.get(f"/api/villages/{village}/schedule")
    assert schedule.status_code == 200
    assert schedule.json()["tz"] == _fixture("schedule.json")["tz"]

    plan = client.get(f"/api/villages/{village}/plans/latest")
    assert plan.status_code == 200
    assert isinstance(plan.json()["assignments"], list)


def test_creating_the_app_leaves_the_real_database_alone(healthy) -> None:
    _, data, before = healthy
    assert (data / "clashpilot.db").is_file()
    assert _stat_real_db() == before


# ------------------------------------------------------------- guarantee 2: the injected village


@pytest.mark.parametrize("route", ["/", "/importer", "/reglages"])
def test_html_pages_set_the_current_village_before_the_application_script(
    healthy, route: str
) -> None:
    client, _, _ = healthy
    response = client.get(route)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    html = response.text
    found = SET_ITEM.search(html)
    assert found, f"no script setting clashpilot.village on {route}: {html!r}"
    app_script = APP_SCRIPT.search(html)
    assert app_script, f"the application script is missing from {route}: {html!r}"
    assert found.start() < app_script.start()
    assert found.group(3) == _village_id(client)


# ----------------------------------------------------------- guarantee 3: the failing manual read


def test_fail_manual_makes_the_manual_read_fail_and_leaves_the_write_alone(
    demo_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CLASHPILOT_DEMO_FAIL_MANUAL", "1")
    with TestClient(_load_demo_app().create_app()) as client:
        village = _village_id(client)

        failed = client.get(f"/api/villages/{village}/manual")
        assert failed.status_code == 500
        detail = failed.json()["detail"]
        assert isinstance(detail["code"], str) and detail["code"]
        assert isinstance(detail["message"], str) and detail["message"]

        written = client.put(f"/api/villages/{village}/manual", json={"builders_total": 3})
        assert written.status_code == 200


def test_the_manual_read_works_without_the_switch(healthy) -> None:
    client, _, _ = healthy
    assert client.get(f"/api/villages/{_village_id(client)}/manual").status_code == 200


# ------------------------------------------------------------------ guarantee 4: help and script


def _node(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    node = shutil.which("node")
    assert node, "node is not on the PATH"
    return subprocess.run(
        [node, *args],
        cwd=ROOT,
        env={**os.environ, **(env or {})},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=110,
        check=False,
    )


@pytest.mark.timeout(120)
def test_help_describes_the_four_options() -> None:
    result = _node("scripts/demo.mjs", "--help")
    assert result.returncode == 0, result.stdout + result.stderr
    for option in ("--port", "--fail-manual", "--no-build", "--dry-run"):
        assert option in result.stdout, f"{option} is not described: {result.stdout!r}"
    assert "8770" in result.stdout


def test_package_json_has_the_demo_script() -> None:
    scripts = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["scripts"]
    assert "scripts/demo.mjs" in scripts.get("demo", "")


# ------------------------------------------------------------------ guarantee 5: the dry run


def _first_json(text: str) -> dict:
    start = text.find("{")
    assert start != -1, f"no JSON object in the output: {text!r}"
    value, _ = json.JSONDecoder().raw_decode(text[start:])
    return value


def _listing(folder: Path) -> list[str] | None:
    return sorted(entry.name for entry in folder.iterdir()) if folder.is_dir() else None


@pytest.mark.timeout(240)
def test_dry_run_prints_a_fresh_data_folder_under_data_demo_and_touches_nothing(
    tmp_path: Path,
) -> None:
    index = ROOT / "frontend" / "dist" / "index.html"
    index_before = index.stat().st_mtime_ns if index.is_file() else None
    listing_before = _listing(DEMO_ROOT)
    db_before = _stat_real_db()
    env = {"CLASHPILOT_DATA_DIR": str(tmp_path / "from-the-environment")}

    first = _node("scripts/demo.mjs", "--dry-run", env=env)
    second = _node("scripts/demo.mjs", "--dry-run", env=env)

    for result in (first, second):
        assert result.returncode == 0, result.stdout + result.stderr
    plans = [_first_json(first.stdout), _first_json(second.stdout)]
    for plan in plans:
        assert {"host", "port", "data_dir", "fail_manual"} <= plan.keys()
        assert plan["host"] == "127.0.0.1"
        assert plan["port"] == 8770
        assert plan["fail_manual"] is False
        folder = Path(plan["data_dir"]).resolve()
        assert folder.parent == DEMO_ROOT.resolve(), folder
        assert folder != (ROOT / "data").resolve()
        assert not folder.is_relative_to(Path(tempfile.gettempdir()).resolve()), folder
        assert folder != (tmp_path / "from-the-environment").resolve()
        ignored = subprocess.run(["git", "check-ignore", "-q", str(folder)], cwd=ROOT, check=False)
        assert ignored.returncode == 0, f"{folder} is not ignored by git"
        assert not folder.exists(), "a dry run creates nothing"
    assert plans[0]["data_dir"] != plans[1]["data_dir"]

    assert _listing(DEMO_ROOT) == listing_before
    assert not (tmp_path / "from-the-environment").exists()
    assert (index.stat().st_mtime_ns if index.is_file() else None) == index_before
    assert _stat_real_db() == db_before


@pytest.mark.timeout(240)
def test_dry_run_reports_the_port_and_the_failure_switch() -> None:
    result = _node("scripts/demo.mjs", "--dry-run", "--port", "8791", "--fail-manual")
    assert result.returncode == 0, result.stdout + result.stderr
    plan = _first_json(result.stdout)
    assert plan["port"] == 8791
    assert plan["fail_manual"] is True


# ----------------------------------------------------------- guarantee 5: the data folder maker


@pytest.mark.timeout(120)
def test_create_demo_data_dir_adds_a_new_empty_folder_and_keeps_the_others(
    tmp_path: Path,
) -> None:
    assert DEMO_SCRIPT.is_file(), "scripts/demo.mjs does not exist"
    root = tmp_path / "demo-root"
    for name in ("first", "second"):
        (root / name).mkdir(parents=True)
        (root / name / "keep.txt").write_text(name, encoding="utf-8")

    code = (
        "const [file, root] = process.argv.slice(1);"
        "const { createDemoDataDir } = await import(file);"
        "console.log(JSON.stringify({ created: String(createDemoDataDir(root)) }));"
    )
    result = _node("--input-type=module", "-e", code, DEMO_SCRIPT.as_uri(), str(root))
    assert result.returncode == 0, result.stdout + result.stderr
    created = Path(_first_json(result.stdout)["created"])
    if not created.is_absolute():
        created = ROOT / created

    assert created.is_dir()
    assert created.parent.resolve() == root.resolve()
    assert created.name not in {"first", "second"}
    assert list(created.iterdir()) == []
    assert sorted(entry.name for entry in root.iterdir()) == sorted(
        ["first", "second", created.name]
    )
    for name in ("first", "second"):
        assert (root / name / "keep.txt").read_text(encoding="utf-8") == name


# ----------------------------------------------------------------- guarantee 6: no deletion call


def _deletions(text: str) -> list[str]:
    return [token for token in FORBIDDEN if token in text]


def test_the_deletion_scan_finds_each_forbidden_call() -> None:
    sample = "\n".join(f"x{token}y" for token in FORBIDDEN)
    assert _deletions(sample) == list(FORBIDDEN)
    assert _deletions((ROOT / "scripts" / "e2e.mjs").read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("path", [DEMO_SCRIPT, DEMO_APP], ids=lambda p: p.name)
def test_the_demo_files_never_delete_anything(path: Path) -> None:
    assert path.is_file(), f"{path.relative_to(ROOT)} does not exist"
    assert _deletions(path.read_text(encoding="utf-8")) == []
