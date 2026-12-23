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
from dbt_portable.findings import Finding

#: Raised when a field is renamed or removed, not when one is added.
SCHEMA_VERSION = 1

AUTOMATIC = "automatic"
IF_IT_COMPILES = "if_it_compiles"
MANUAL = "manual"
_STATUS_LABELS = {
    AUTOMATIC: "rewritten automatically",
    IF_IT_COMPILES: "rewritten if it compiles on every dialect",
    MANUAL: "to do by hand",
}
_WHY_MANUAL = {
    SUPPORT_MANUAL: "A dbt macro exists, but its argument order or result type varies by adapter: a wrong guess "
    "would change the data without failing the build.",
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
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": {"name": "dbt-portable", "version": version("dbt-portable")},
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "command": command,
        "source": source,
        "targets": targets,
        "applied": applied,
        "summary": {
            "files_scanned": len(scanned),
            "files_with_findings": len({i["file"] for i in items}),
            "files_changed": len(changed),
            "findings": len(items),
            "by_status": {s: status[s] for s in _STATUS_LABELS},
            "by_confidence": _count(items, "confidence"),
            "by_rule": _count(items, "rule"),
            "by_kind": _count(items, "kind"),
        },
        "files": [
            {
                "path": path,
                "findings": sum(i["file"] == path for i in items),
                "manual": sum(i["file"] == path and i["status"] == MANUAL for i in items),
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
        "why_manual": _WHY_MANUAL.get(f.support),
    }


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
    for title, key in (("Confidence", "by_confidence"), ("Rule", "by_rule"), ("Issue", "by_kind")):
        if summary[key]:
            lines += ["", f"| {title} | Findings |", "|---|---|"]
            lines += [f"| {_cell(name)} | {n} |" for name, n in summary[key].items()]

    by_hand = [i for i in items if i["status"] == MANUAL]
    lines += ["", f"## To do by hand ({len(by_hand)})", ""]
    if not by_hand:
        lines.append("Nothing.")
    for i in by_hand:
        lines += [f"### {i['id']}. {_cell(i['kind'])}", "", f"{_where(i)}{_on(i)}", "", *_fence(i["snippet"], "sql"), ""]
        lines += [i["why_manual"], "", "Suggestion:", "", *_fence(i["advice"], "text"), ""]

    automatic = [i for i in items if i["status"] != MANUAL]
    lines += ["", f"## Rewrites ({len(automatic)})", ""]
    if not automatic:
        lines.append("None.")
    for i in automatic:
        lines += [f"### {i['id']}. {_cell(i['kind'])}", "", f"{_where(i)}{_on(i)}", ""]
        lines += [f"{_STATUS_LABELS[i['status']].capitalize()}. Confidence: {i['confidence']}. Rule: `{i['rule']}`.", ""]
        lines += [*_fence(i["snippet"], "sql"), "", "becomes", "", *_fence(i["rewrite"], "sql"), ""]

    lines += ["", "## All findings", ""]
    lines += ["| # | File | Line | Issue | Dialects | Support | Confidence | Rule |", "|---|---|---|---|---|---|---|---|"]
    for i in items:
        lines.append(
            f"| {i['id']} | `{i['file']}` | {i['line']} | {_cell(i['kind'])} | {', '.join(i['dialects'])} "
            f"| {i['support']} | {i['confidence']} | {i['rule']} |"
        )
    lines += ["", "## Files", "", "| File | Findings | By hand |" + (" Changed |" if rewrites else "")]
    lines.append("|---|---|---|" + ("---|" if rewrites else ""))
    for f in report["files"]:
        changed = f" {'yes' if f['changed'] else 'no'} |" if rewrites else ""
        lines.append(f"| `{f['path']}` | {f['findings']} | {f['manual']} |{changed}")

    if report["changes"]:
        lines += ["", "## Changes"]
        for change in report["changes"]:
            lines += ["", f"### `{change['file']}`", "", *_fence(change["diff"], "diff")]

    lines += [
        "",
        "## How to read this",
        "",
        "- **run-verified**: executed, and the value was right.",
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
