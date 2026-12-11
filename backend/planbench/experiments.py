"""The experiment files of the bench (SPEC 4.6, protocol): listing and validation.

An experiment is `<dir>/<id>.json`; its two measures (`baseline`, `candidate`) are file names
relative to `<dir>/<id>/`. The verdict stored in the file must be the one `compare` computes from
those measures, and `kept` needs a `keep` verdict. A time measured on one pass never keeps an
experiment: when every improved measure is a `seconds.median`, each of those pairs needs at least
four values in `seconds.passes` on both sides.

Reads files only; the bench never writes or deletes anything here.
"""

from __future__ import annotations

import json
from pathlib import Path, PurePath
from typing import Any

from planbench import compare as rule

KEYS = (
    "id",
    "theme",
    "title",
    "hypothesis",
    "changes",
    "baseline",
    "candidate",
    "verdict",
    "kept",
    "pinned_changes",
    "notes",
)
THEMES = ("solver", "heuristics", "objective")
MIN_PASSES = 4


def files(folder: Path) -> list[Path]:
    """The experiment files of a folder (absent or empty folder: none), by name."""
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.glob("*.json") if path.is_file())


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def documents(folder: Path) -> list[dict[str, Any]]:
    """The experiment documents that can be read, by file name."""
    found = []
    for path in files(folder):
        try:
            doc = read(path)
        except ValueError:
            continue
        if isinstance(doc, dict):
            found.append(doc)
    return found


def line(doc: dict[str, Any]) -> str:
    kept = "gardée" if doc.get("kept") is True else "abandonnée"
    return f"{doc.get('id')}  {doc.get('theme')}  {doc.get('verdict')}  {kept}"


def _measure(folder: Path, name: Any, role: str) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(name, str) or not name or PurePath(name).name != name:
        return None, f"`{role}` must name a file of {folder.name}/"
    path = folder / name
    if not path.is_file():
        return None, f"`{role}` names {name}, which does not exist under {folder.name}/"
    try:
        data = read(path)
    except ValueError:
        return None, f"`{role}` {name} is not valid JSON"
    if not isinstance(data, dict) or not isinstance(data.get("scenarios"), dict):
        return None, f"`{role}` {name} is not a measure file"
    return data, None


def _passes(data: dict[str, Any], item: dict[str, Any]) -> int:
    entry = data["scenarios"][item["scenario"]]["engines"][item["engine"]]
    return len(entry["seconds"]["passes"])


def problems(path: Path) -> list[str]:
    """What is wrong with one experiment file, empty when it is valid."""
    try:
        doc = read(path)
    except ValueError as error:
        return [f"is not valid JSON ({error})"]
    if not isinstance(doc, dict):
        return ["must hold one JSON object"]
    missing = [key for key in KEYS if key not in doc]
    if missing:
        return [f"misses {', '.join(missing)}"]
    found: list[str] = []
    if doc["id"] != path.stem:
        found.append(f"`id` {doc['id']!r} differs from the file name")
    if doc["theme"] not in THEMES:
        found.append(f"`theme` must be one of {', '.join(THEMES)}")
    if not isinstance(doc["kept"], bool):
        found.append("`kept` must be true or false")
    folder = path.parent / path.stem
    baseline, error = _measure(folder, doc["baseline"], "baseline")
    candidate, other = _measure(folder, doc["candidate"], "candidate")
    found += [message for message in (error, other) if message]
    if found or baseline is None or candidate is None:
        return found
    result = rule.compare(baseline, candidate)
    if doc["verdict"] != result["verdict"]:
        found.append(f"`verdict` is {doc['verdict']!r}, compare gives {result['verdict']!r}")
    if doc["kept"] is True and result["verdict"] != "keep":
        found.append("`kept` is true but the verdict is not keep")
    improved = result["improved"]
    if doc["kept"] is True and improved and all(i["metric"] == rule.TIME_METRIC for i in improved):
        short = [
            f"{i['scenario']} {i['engine']}"
            for i in improved
            if min(_passes(baseline, i), _passes(candidate, i)) < MIN_PASSES
        ]
        if short:
            found.append(
                f"`kept` is true on times alone, but {', '.join(short)} has fewer than "
                f"{MIN_PASSES} passes in `seconds.passes` of the two measures"
            )
    return found


def check(folder: Path) -> list[str]:
    """One message per violation, each starting with the name of the experiment file."""
    return [f"{path.name}: {message}" for path in files(folder) for message in problems(path)]
