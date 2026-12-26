"""The report of a run, as data. The Markdown and the JSON files are both written from
it, so they can't disagree."""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable
from datetime import datetime, timezone
from difflib import unified_diff
from importlib.metadata import version
from pathlib import Path
from typing import Any

from dbt_portable.constants import (
    MACRO_REFERENCE,
    SUPPORT_CONFIG_WARNING,
    SUPPORT_MANUAL,
    SUPPORT_NO_MACRO,
    SUPPORT_REGISTERED,
    SUPPORT_SQLGLOT_FALLBACK,
)
from dbt_portable.converted import READ, REFUSED, OnTarget
from dbt_portable.findings import Finding
from dbt_portable.warehouse_types import WarehouseTypes

#: Raised when a field is renamed or removed, not when one is added.
SCHEMA_VERSION = 1

#: The rule that reads SQL expressions. The others are about settings, YAML and Jinja strings.
SQL_RULE = "sql-expressions"

AUTOMATIC = "automatic"
IF_IT_COMPILES = "if_it_compiles"
MANUAL = "manual"
_STATUS_LABELS = {
    AUTOMATIC: "rewritten automatically",
    IF_IT_COMPILES: "rewritten if it compiles on every dialect",
    MANUAL: "to do by hand",
}
_WHY_MANUAL = {
    SUPPORT_MANUAL: "The function exists on most dialects, but its arguments, result type or value vary: a wrong "
    "guess would change the data without failing the build.",
    SUPPORT_NO_MACRO: "No dbt macro covers it, and no translation could be trusted to return the same value.",
    SUPPORT_CONFIG_WARNING: "The configuration may not be supported on every dialect. Changing it is your decision.",
}

Changes = list[tuple[Path, str, str]]


def build(
    *,
    command: str,
    project_dir: Path,
    source: str,
    targets: list[str],
    files: Iterable[Path],
    findings: list[Finding],
    changes: Changes | None = None,
    applied: bool = False,
    on_target: OnTarget | None = None,
    expressions: int | None = None,
    types: WarehouseTypes | None = None,
) -> dict[str, Any]:
    """`changes` is None for `analyze`, which compiles nothing: what depends on a
    compilation is then still unknown."""
    scanned = sorted({_relative(f, project_dir) for f in files})
    items = [_finding(f, project_dir, targets, compiled=changes is not None) for f in findings]
    items.sort(key=lambda i: (i["file"], i["line"], i["column"] or 0))
    for number, item in enumerate(items, 1):
        item["id"] = number
    changed = {_relative(path, project_dir): _diff(before, after) for path, before, after in changes or []}
    status = Counter(i["status"] for i in items)
    by_hand = sum(i["status"] == MANUAL and i["rule"] == SQL_RULE for i in items)
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": {"name": "dbt-portable", "version": version("dbt-portable")},
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "command": command,
        "source": source,
        "targets": targets,
        "applied": applied,
        "dbt_on_target": {"status": on_target.status, "message": on_target.message or None} if on_target else None,
        "summary": {
            "files_scanned": len(scanned),
            "files_with_findings": len({i["file"] for i in items}),
            "files_changed": len(changed),
            "automatic_percent": round(100 * (len(items) - status[MANUAL]) / len(items), 1) if items else 100.0,
            "expressions": {
                "total": expressions,
                "by_hand": by_hand,
                "nothing_by_hand_percent": round(100 * (expressions - by_hand) / expressions, 1),
            }
            if expressions
            else None,
            "types": {
                "models": len(types.asked),
                "known": len(types.asked) - len(types.unknown),
                "unknown": [{"file": p, "model": _model(p), "reason": why} for p, why in sorted(types.unknown.items())],
                "to_do": types.to_do if types.unknown else None,
            }
            if types and types.asked
            else None,
            "findings": len(items),
            "by_status": {s: status[s] for s in _STATUS_LABELS},
            "by_confidence": _count(items, "confidence"),
            "by_rule": _count(items, "rule"),
            "by_kind": _count(items, "kind"),
        },
        "files": [
            {
                "path": path,
                "model": _model(path),
                "findings": sum(i["file"] == path for i in items),
                "manual": sum(i["file"] == path and i["status"] == MANUAL for i in items),
                "lines": sorted({i["line"] for i in items if i["file"] == path}),
                "manual_lines": sorted({i["line"] for i in items if i["file"] == path and i["status"] == MANUAL}),
                "changed": path in changed,
            }
            for path in sorted({*scanned, *changed, *(i["file"] for i in items)})
        ],
        "findings": items,
        "changes": [{"file": path, "diff": diff} for path, diff in changed.items()],
    }


def _finding(f: Finding, project_dir: Path, targets: list[str], compiled: bool) -> dict[str, Any]:
    status = AUTOMATIC
    if f.support in _WHY_MANUAL:
        status = MANUAL
    elif f.support in (SUPPORT_SQLGLOT_FALLBACK, SUPPORT_REGISTERED) and not compiled:
        status = IF_IT_COMPILES
    return {
        "id": 0,
        "file": _relative(f.file, project_dir),
        "model": _model(_relative(f.file, project_dir)),
        "line": f.line,
        "end_line": max(f.end_line, f.line),
        "column": f.column or None,
        "rule": f.rule,
        "kind": f.kind,
        "dialects": list(f.dialects) or targets,
        "status": status,
        "support": f.support,
        "confidence": f.confidence,
        "snippet": f.snippet,
        "rewrite": None if status == MANUAL else f.macro,
        "advice": f.macro if status == MANUAL else None,
        "why_manual": _why_manual(f) if status == MANUAL else None,
        "evidence": [
            {"dialect": d, "engine": v.engine, "date": v.date, "caveat": v.caveat or None}
            for d, v in f.evidence.items()
            if (v.step and v.engine or v.caveat) and status != MANUAL
        ],
    }


def _why_manual(f: Finding) -> str:
    failures = [v.failure for v in f.evidence.values() if v.failure]
    return " ".join(failures) or _WHY_MANUAL[f.support]


def _model(path: str) -> str | None:
    return Path(path).stem if path.startswith("models/") and path.endswith(".sql") else None


def _count(items: list[dict[str, Any]], key: str) -> dict[str, int]:
    return dict(sorted(Counter(i[key] for i in items).items(), key=lambda kv: (-kv[1], kv[0])))


def _relative(path: Path, project_dir: Path) -> str:
    return path.relative_to(project_dir).as_posix() if path.is_relative_to(project_dir) else path.as_posix()


def _diff(before: str, after: str) -> str:
    return "\n".join(unified_diff(before.splitlines(), after.splitlines(), "source", "rewritten", lineterm=""))


def write(out: Path, report: dict[str, Any]) -> tuple[Path, Path]:
    """Writes `<out>.md` and `<out>.json`, whichever of the two `out` names."""
    base = out.with_suffix("") if out.suffix in (".md", ".json") else out
    markdown, data = base.with_name(base.name + ".md"), base.with_name(base.name + ".json")
    out.parent.mkdir(parents=True, exist_ok=True)
    markdown.write_text(to_markdown(report), encoding="utf-8")
    data.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return markdown, data


# -- Markdown ---------------------------------------------------------------------


def to_markdown(report: dict[str, Any]) -> str:
    summary, items = report["summary"], report["findings"]
    rewrites = report["command"] != "analyze"
    lines = [
        "# Cross-database portability report",
        "",
        f"`dbt-portable {report['command']}` {report['tool']['version']}, {report['generated_at']}",
        "",
        f"From **{report['source']}** to **{', '.join(report['targets'])}**.",
    ]
    if rewrites:
        done = "The files were rewritten." if report["applied"] else "Dry run: no file was changed."
        lines += ["", done]
    lines += ["", "## Summary", "", "| | |", "|---|---|"]
    lines += [f"| Files scanned | {summary['files_scanned']} |", f"| Files with findings | {summary['files_with_findings']} |"]
    if rewrites:
        lines.append(f"| Files {'changed' if report['applied'] else 'to change'} | {summary['files_changed']} |")
    lines.append(f"| Findings | {summary['findings']} |")
    lines += [f"| … {_STATUS_LABELS[s]} | {n} |" for s, n in summary["by_status"].items() if n or s == MANUAL]
    lines.append(f"| Findings rewritten automatically | {summary['automatic_percent']} % |")
    if found := summary["expressions"]:
        share = f"{found['nothing_by_hand_percent']} % of {found['total']}"
        lines.append(f"| SQL expressions with nothing to do by hand | {share} |")

    if types := summary["types"]:
        lines.append(f"| Models whose types are known | {types['known']} of {types['models']} |")

    lines += _unknown_types(report)
    lines += _dbt_on_target(report)
    lines += ["", "## Models and files", ""]
    lines += ["| Model | File | Findings | By hand | Lines to do by hand |", "|---|---|---|---|---|"]
    for f in sorted(report["files"], key=lambda f: (-f["manual"], f["path"])):
        name = f"**{f['model']}**" if f["model"] else ""
        todo = ", ".join(map(str, f["manual_lines"]))
        lines.append(f"| {name} | `{f['path']}` | {f['findings']} | {f['manual']} | {todo} |")

    by_hand = [i for i in items if i["status"] == MANUAL]
    lines += ["", f"## To do by hand ({len(by_hand)})", ""]
    if not by_hand:
        lines.append("Nothing.")
    for i in by_hand:
        lines += [f"### {_title(i)}, {_lines(i)}: {_cell(i['kind'])}", "", f"{_where(i)}{_on(i)}", ""]
        lines += _fence(i["snippet"], "sql")
        lines += ["", i["why_manual"], "", "Suggestion, not checked:", "", *_fence(i["advice"], "sql"), ""]

    caveats: dict[tuple[str, str, str], list[str]] = {}
    for i in items:
        for e in i["evidence"]:
            if e["caveat"]:
                caveats.setdefault((i["kind"], e["dialect"], e["caveat"]), []).append(f"`{i['file']}:{i['line']}`")
    if caveats:
        why = "It depends on something the SQL doesn't show: the type of a column, or equal rows."
        lines += ["", "## Rewritten, but to check", "", why, ""]
        lines += ["| Issue | On | What can differ | Where |", "|---|---|---|---|"]
        for (kind, dialect, caveat), places in caveats.items():
            lines.append(f"| {_cell(kind)} | {dialect} | {_cell(caveat)} | {', '.join(dict.fromkeys(places))} |")

    lines += ["", "## Every finding, by file"]
    for f in report["files"]:
        found = [i for i in items if i["file"] == f["path"]]
        if not found:
            continue
        lines += ["", f"### {_title(found[0])}", "", f"`{f['path']}`", ""]
        lines += ["| Line | Status | Issue | Before | After | Confidence | Rule |", "|---|---|---|---|---|---|---|"]
        for i in found:
            after = _code(i["rewrite"]) if i["rewrite"] else "**by hand**"
            status = {AUTOMATIC: "auto", IF_IT_COMPILES: "auto if it compiles", MANUAL: "by hand"}[i["status"]]
            lines.append(
                f"| {_lines(i, short=True)} | {status} | {_cell(i['kind'])} | {_code(i['snippet'])} | {after} "
                f"| {i['confidence']} | {i['rule']} |"
            )

    if report["changes"]:
        lines += ["", "## Changes"]
        for change in report["changes"]:
            lines += ["", f"### `{change['file']}`", "", *_fence(change["diff"], "diff")]

    lines += [
        "",
        "## How to read this",
        "",
        "- **run-verified**: executed, and the value was right.",
        "- **emulator-verified**: the same, on an emulator of the warehouse, which can differ from it.",
        "- **compile-verified**: dbt compiles it. The value was not checked.",
        "- **sqlglot-unverified**: only sqlglot's word for it, or a pattern match.",
        "",
        "Compare the values on each warehouse: SQL that compiles can still return something else.",
    ]
    if not rewrites:
        lines += ["", "## dbt cross-database macros", "", "| Macro | Purpose |", "|---|---|"]
        lines += [f"| `dbt.{macro}` | {purpose} |" for macro, purpose in MACRO_REFERENCE.items()]
        lines += ["", "https://docs.getdbt.com/reference/dbt-jinja-functions/cross-database-macros"]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)) + "\n"


def _unknown_types(report: dict[str, Any]) -> list[str]:
    types = report["summary"]["types"]
    if not types or not types["unknown"]:
        return []
    rows = [f"| `{u['file']}` | {_cell(u['reason'])} |" for u in types["unknown"]]
    return [
        "",
        f"## Models whose types are unknown ({len(rows)})",
        "",
        f"What depends on the type of a column is left by hand there. {types['to_do']}",
        "",
        "| Model | Why |",
        "|---|---|",
        *rows,
    ]


def _dbt_on_target(report: dict[str, Any]) -> list[str]:
    found, target = report["dbt_on_target"], ", ".join(report["targets"])
    if not found or found["status"] not in (READ, REFUSED):
        return []
    if found["status"] == READ:
        return ["", f"dbt reads the converted project on **{target}**."]
    return [
        "",
        f"## Before `dbt build`: dbt can't read the project on {target}",
        "",
        "It isn't in the counts above. dbt stops at its first error, so there may be others:",
        "",
        *_fence(found["message"] or "", "text"),
    ]


def _title(item: dict[str, Any]) -> str:
    return item["model"] or f"`{item['file']}`"


def _lines(item: dict[str, Any], short: bool = False) -> str:
    several = item["end_line"] > item["line"]
    numbers = f"{item['line']}-{item['end_line']}" if several else str(item["line"])
    return numbers if short else f"line{'s' if several else ''} {numbers}"


def _code(text: str) -> str:
    """SQL on one line, in a table cell."""
    text = _cell(text)
    ticks = "`" * (1 + max((len(run) for run in re.findall("`+", text)), default=0))
    space = " " if "`" in text else ""
    return f"{ticks}{space}{text}{space}{ticks}"


def _where(item: dict[str, Any]) -> str:
    end = f"-{item['end_line']}" if item["end_line"] > item["line"] else ""
    return f"`{item['file']}:{item['line']}{end}`"


def _on(item: dict[str, Any]) -> str:
    return f", for {', '.join(item['dialects'])}" if item["dialects"] else ""


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _fence(text: str, language: str) -> list[str]:
    # Longer than any run of backticks inside, or the block would end early.
    fence = "`" * max(3, 1 + max((len(run) for run in re.findall("`+", text)), default=0))
    return [f"{fence}{language}", text, fence]
