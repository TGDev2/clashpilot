"""The final report of the bench, in French Markdown (SPEC 4.6, ADR-T4).

Pure: no I/O, no clock. Nothing but the values of the input files reaches the text, so the same
inputs give the same bytes. The regression section follows ADR-T4: every measure worse than
before is listed, with no tolerance beyond the comparison rule itself.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from planbench import compare as rule

Measure = Mapping[str, Any]
MAINTAINABILITY_SCENARIO = "maintainability"
UNKNOWN = "—"


def number(value: Any) -> str:
    """A value as text: integers as they are, floats without trailing zeros, null as a dash."""
    if value is None:
        return UNKNOWN
    if isinstance(value, bool):
        return "oui" if value else "non"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        text = format(round(value, 6), "f").rstrip("0").rstrip(".")
        return text if text not in ("", "-0") else "0"
    return str(value)


def gap(before: Any, after: Any) -> str:
    """The figure of a change: a signed difference for numbers, `=` or `changé` otherwise."""
    numbers = all(isinstance(v, int | float) and not isinstance(v, bool) for v in (before, after))
    if not numbers:
        return "=" if before == after else "changé"
    difference = after - before
    if difference == 0:
        return "0"
    return ("+" if difference > 0 else "") + number(difference)


def ratio(before: Any, after: Any) -> str:
    if not isinstance(before, int | float) or not isinstance(after, int | float) or before <= 0:
        return UNKNOWN
    return f"x{after / before:.2f}"


def table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join(" --- " for _ in header) + "|"]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return lines


def _pairs(
    before: Measure, after: Measure
) -> list[tuple[str, str, Measure | None, Measure | None]]:
    old, new = rule.scenarios_of(before), rule.scenarios_of(after)
    pairs: list[tuple[str, str, Measure | None, Measure | None]] = []
    for scenario in sorted(set(old) | set(new), key=rule.scenario_key):
        first = old.get(scenario, {}).get("engines", {})
        second = new.get(scenario, {}).get("engines", {})
        for engine in sorted(set(first) | set(second), key=rule.engine_key):
            pairs.append((scenario, engine, first.get(engine), second.get(engine)))
    return pairs


def _by_scenario(
    pairs: Sequence[tuple[str, str, Measure | None, Measure | None]],
) -> list[tuple[str, list[tuple[str, Measure | None, Measure | None]]]]:
    grouped: dict[str, list[tuple[str, Measure | None, Measure | None]]] = {}
    for scenario, engine, first, second in pairs:
        grouped.setdefault(scenario, []).append((engine, first, second))
    return list(grouped.items())


def _usable(entry: Measure | None) -> bool:
    return entry is not None and entry.get("status") == "ok"


def _state(entry: Measure | None) -> str:
    return "absent" if entry is None else "erreur" if entry.get("status") == "error" else "ok"


# --------------------------------------------------------------------------- sections


def summary_section(before: Measure, after: Measure, result: Mapping[str, Any]) -> list[str]:
    lines = [
        "## Résumé",
        "",
        f"- Mesure avant : commit `{before.get('commit', UNKNOWN)}`.",
        f"- Mesure après : commit `{after.get('commit', UNKNOWN)}`.",
        f"- Mesures meilleures : {len(result['improved'])}.",
        f"- Mesures moins bonnes : {len(result['degraded'])}.",
        f"- Mesures inchangées : {len(result['unchanged'])}.",
        f"- Couples non comparables (empreinte différente) : {len(result['not_comparable'])}.",
        f"- Scénarios ou moteurs absents d'un côté : {len(result['missing'])}.",
        f"- Verdict de la comparaison : `{result['verdict']}`.",
    ]
    for entry in result["not_comparable"]:
        lines.append(f"- Non comparable : {entry['scenario']} ({entry['engine']}).")
    for entry in result["missing"]:
        what = (
            entry["scenario"]
            if entry["engine"] is None
            else f"{entry['scenario']} ({entry['engine']})"
        )
        side = "avant" if entry["absent"] == "before" else "après"
        lines.append(f"- Absent de la mesure {side} : {what}.")
    return lines


def performance_section(before: Measure, after: Measure) -> list[str]:
    lines = ["## Performance", "", "Médiane du temps de `POST plans`, en secondes.", ""]
    for scenario, engines in _by_scenario(_pairs(before, after)):
        rows = []
        for engine, first, second in engines:
            if _usable(first) and _usable(second):
                old, new = first["seconds"]["median"], second["seconds"]["median"]  # type: ignore[index]
                rows.append([engine, number(old), number(new), ratio(old, new)])
            else:
                rows.append([engine, _state(first), _state(second), UNKNOWN])
        lines += [f"### {scenario}", "", *table(["Moteur", "Avant", "Après", "Rapport"], rows), ""]
    return lines[:-1] if lines[-1] == "" else lines


def quality_rows(first: Measure, second: Measure) -> list[list[str]]:
    old, new = rule.measures_of(first), rule.measures_of(second)
    return [
        [
            metric,
            number(old[metric][0]),
            number(new[metric][0]),
            gap(old[metric][0], new[metric][0]),
        ]
        for metric in old
        if metric in new and metric != rule.TIME_METRIC
    ]


def quality_section(before: Measure, after: Measure) -> list[str]:
    lines = ["## Qualité de planification", ""]
    for scenario, engines in _by_scenario(_pairs(before, after)):
        rows: list[list[str]] = []
        for engine, first, second in engines:
            if _usable(first) and _usable(second):
                rows += [[engine, *row] for row in quality_rows(first, second)]  # type: ignore[arg-type]
            else:
                rows.append([engine, "statut", _state(first), _state(second), UNKNOWN])
        header = ["Moteur", "Mesure", "Avant", "Après", "Écart"]
        lines += [f"### {scenario}", "", *table(header, rows), ""]
    return lines[:-1] if lines[-1] == "" else lines


def size_section(before: Measure, after: Measure) -> list[str]:
    rows = [
        [
            f"{row['group']}.{row['metric']}",
            number(row["before"]),
            number(row["after"]),
            gap(row["before"], row["after"]),
        ]
        for row in rule.compare_size(before, after)
    ]
    lines = ["## Maintenabilité", ""]
    if not rows:
        return [*lines, "Pas de mesure de maintenabilité des deux côtés."]
    return [
        *lines,
        "Plus petit est meilleur ; la durée de la vérification n'est une régression qu'au double.",
        "",
        *table(["Mesure", "Avant", "Après", "Écart"], rows),
    ]


def regressions(before: Measure, after: Measure, result: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every degraded element, then every maintainability measure larger after than before."""
    found = [dict(item) for item in result["degraded"]]
    for row in rule.compare_size(before, after):
        larger = row["after"] > row["before"]
        if row["metric"] == "verify_seconds":
            larger = row["verdict"] < 0
        if larger:
            found.append(
                {
                    "scenario": MAINTAINABILITY_SCENARIO,
                    "engine": row["group"],
                    "metric": row["metric"],
                    "before": row["before"],
                    "after": row["after"],
                }
            )
    return found


def regressions_section(
    found: Sequence[Mapping[str, Any]], explanations: Sequence[Mapping[str, Any]]
) -> list[str]:
    lines = ["## Régressions", ""]
    if not found:
        return [*lines, "Aucune"]
    texts = {
        (e.get("scenario"), e.get("engine"), e.get("metric")): str(e.get("explanation", ""))
        for e in explanations
    }
    for item in found:
        key = (item["scenario"], item["engine"], item["metric"])
        lines.append(
            f"- {item['scenario']} · {item['engine']} · {item['metric']} : "
            f"{number(item['before'])} → {number(item['after'])}"
        )
        text = texts.get(key, "").strip()
        if text:
            lines += [f"  {line}" for line in text.splitlines()]
        else:
            lines.append("  Sans explication")
    return lines


def experiments_section(title: str, experiments: Sequence[Measure]) -> list[str]:
    lines = [f"## {title}", ""]
    if not experiments:
        return [*lines, "Aucune expérience."]
    for doc in experiments:
        lines += [
            f"### {doc.get('id')} — {doc.get('title')}",
            "",
            f"- Thème : {doc.get('theme')}.",
            f"- Hypothèse : {doc.get('hypothesis')}",
            f"- Verdict du banc : `{doc.get('verdict')}`.",
        ]
        changes = doc.get("changes") or []
        if changes:
            lines.append("- Changements :")
            lines += [f"  - {change}" for change in changes]
        if doc.get("notes"):
            lines.append(f"- Notes : {doc['notes']}")
        lines.append("")
    return lines[:-1]


def tracked_section(before: Measure) -> list[str]:
    lines = ["## Mode suivi (information)", ""]
    tracked = before.get("informational", {}).get("tracked", {}).get("scenarios", {})
    if not tracked:
        return [*lines, "La mesure avant ne porte pas de mesure en mode suivi."]
    lines += [
        "Variante informative de la mesure avant (stocks et revenus suivis), jamais comparée.",
        "",
    ]
    rows = []
    for scenario in sorted(tracked, key=rule.scenario_key):
        engines = tracked[scenario].get("engines", {})
        for engine in sorted(engines, key=rule.engine_key):
            entry = engines[engine]
            if entry.get("status") != "ok":
                rows.append([scenario, engine, "erreur", UNKNOWN, UNKNOWN, UNKNOWN, UNKNOWN])
                continue
            quality = entry["quality"]
            rows.append(
                [
                    scenario,
                    engine,
                    number(quality["planned"]),
                    number(quality["goal_finish_s"]),
                    number(sum(quality["idle_s"].values())),
                    number(entry["proof"]["kind"]),
                    number(entry["seconds"]["median"]),
                ]
            )
    header = [
        "Scénario",
        "Moteur",
        "Planifiées",
        "Fin de l'objectif",
        "Inactivité",
        "Preuve",
        "Médiane",
    ]
    return [*lines, *table(header, rows)]


# --------------------------------------------------------------------------- the report


def build(
    before: Measure,
    after: Measure,
    experiments: Sequence[Measure],
    explanations: Sequence[Mapping[str, Any]],
) -> str:
    """The Markdown report, LF line endings, one final newline."""
    result = rule.compare(before, after)
    kept = [doc for doc in experiments if doc.get("kept") is True]
    dropped = [doc for doc in experiments if doc.get("kept") is not True]
    blocks = [
        ["# Rapport du banc de planification", ""],
        summary_section(before, after, result),
        performance_section(before, after),
        quality_section(before, after),
        size_section(before, after),
        regressions_section(regressions(before, after, result), explanations),
        experiments_section("Expériences gardées", kept),
        experiments_section("Expériences abandonnées", dropped),
        tracked_section(before),
    ]
    return "\n\n".join("\n".join(block).strip("\n") for block in blocks) + "\n"
