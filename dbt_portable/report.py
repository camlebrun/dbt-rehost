"""Reporter — rich terminal output, and the Markdown diff. The full report is audit.py."""

from __future__ import annotations

import re
from difflib import unified_diff
from pathlib import Path

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from dbt_portable.audit import MANUAL
from dbt_portable.constants import (
    SUPPORT_HARDCODED,
    SUPPORT_MANUAL,
    SUPPORT_NATIVE,
    SUPPORT_REGISTERED,
    SUPPORT_SQLGLOT_FALLBACK,
    SUPPORT_TARGET_TERNARY,
)
from dbt_portable.converted import READ, REFUSED, OnTarget
from dbt_portable.findings import Finding

#: Lines shown for each list, and the length of a reason: the report has them all.
_SHOWN = 5
_REASON = 240


class Reporter:
    def __init__(self, project_dir: Path) -> None:
        self.project_dir = project_dir
        self.console = Console()
        self.error_console = Console(stderr=True)

    def relative(self, path: Path) -> Path:
        return path.relative_to(self.project_dir) if path.is_relative_to(self.project_dir) else path

    def render_findings_table(self, findings: list[Finding]) -> None:
        table = Table(title="Non-portable SQL found", show_lines=True)
        table.add_column("File", style="cyan", ratio=3, overflow="fold")
        table.add_column("Line", justify="right", style="magenta", ratio=1)
        table.add_column("Issue", style="yellow", ratio=2)
        table.add_column("Support", style="bold", ratio=2)
        table.add_column("Confidence", ratio=2)
        table.add_column("Snippet", style="white", ratio=3, overflow="fold")
        table.add_column("Suggested macro", style="green", ratio=3, overflow="fold")

        support_style = {
            SUPPORT_NATIVE: "[green]" + SUPPORT_NATIVE + "[/green]",
            SUPPORT_SQLGLOT_FALLBACK: "[yellow]" + SUPPORT_SQLGLOT_FALLBACK + "[/yellow]",
            SUPPORT_HARDCODED: "[green]" + SUPPORT_HARDCODED + "[/green]",
            SUPPORT_REGISTERED: "[green]" + SUPPORT_REGISTERED + "[/green]",
            SUPPORT_MANUAL: "[red]" + SUPPORT_MANUAL + "[/red]",
            SUPPORT_TARGET_TERNARY: "[green]" + SUPPORT_TARGET_TERNARY + "[/green]",
        }

        for f in findings:
            rel = f.file.relative_to(self.project_dir)
            table.add_row(
                str(rel),
                str(f.line),
                f.kind,
                support_style.get(f.support, f.support),
                f.confidence,
                # escape(): SQL like `x[offset(1)]` would be read as rich markup.
                escape(f.snippet),
                escape(f.macro),
            )

        self.console.print(table)

    def write_diff(self, out_path: Path, title: str, changed: list[tuple[Path, str, str]]) -> None:
        lines = [f"# {title}", "", f"Files changed: {len(changed)}."]
        for path, original, updated in changed:
            rel = path.relative_to(self.project_dir)
            diff = list(unified_diff(original.splitlines(), updated.splitlines(), "source", "fixed", lineterm=""))
            # Longer than any run of backticks inside, or the block would end early.
            fence = "`" * max(3, 1 + max(len(run) for line in diff for run in re.findall("`+", line) or [""]))
            lines += ["", f"## `{rel}`", "", f"{fence}diff", *diff, fence]
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def render_diff(self, path: Path, original: str, updated: str) -> None:
        rel = path.relative_to(self.project_dir)
        self.console.print(f"[bold cyan]{rel}[/bold cyan]")
        # strict=False: display-only diff, tolerant of a rule fix that adds/removes
        # a line (unlike function_probe.py's zip, which must be 1:1 by construction).
        for old_line, new_line in zip(original.splitlines(), updated.splitlines(), strict=False):
            if old_line != new_line:
                self.console.print(f"  [red]- {escape(old_line.strip())}[/red]")
                self.console.print(f"  [green]+ {escape(new_line.strip())}[/green]")

    def analyze_summary(self, out: Path, files: list[Path], findings: list[Finding]) -> None:
        by_kind: dict[str, int] = {}
        for f in findings:
            by_kind[f.kind] = by_kind.get(f.kind, 0) + 1
        breakdown = "\n".join(f"  - {kind}: {count}" for kind, count in sorted(by_kind.items())) or "  (none)"

        report_path = self.relative(out)
        self.console.print(
            Panel.fit(
                f"[bold]Files scanned:[/bold] {len(files)}\n"
                f"[bold]Findings:[/bold] {len(findings)}\n"
                f"{breakdown}\n\n"
                f"[bold]Report written to:[/bold] {report_path} and {report_path.with_suffix('.json').name}",
                title="✔ analyze complete",
                border_style="green",
            )
        )

    def on_target(self, target: str, found: OnTarget) -> None:
        if found.status == READ:
            self.console.print(f"[green]✔[/green] dbt reads the converted project on {target}.")
        elif found.status == REFUSED:
            self.console.print(
                f"[yellow]Before `dbt build`, dbt can't read the converted project on {target}.[/yellow] "
                "It stops at its first error, there may be others:"
            )
            self.console.print(escape(found.message))

    def what_is_left(self, report: dict, written_to: str = "") -> None:
        """The end of the output, from the report's own findings: a green check alone reads as a success."""
        by_hand = [(i, i["why_manual"]) for i in report["findings"] if i["status"] == MANUAL]
        caveats = [(i, next((e["caveat"] for e in i["evidence"] if e["caveat"]), "")) for i in report["findings"]]
        to_check = [(item, caveat) for item, caveat in caveats if caveat]
        if not by_hand and not to_check:
            self.console.print("[green]Nothing left to do by hand or to check.[/green]")
            return
        for title, found in (("to do by hand", by_hand), ("to check", to_check)):
            if not found:
                continue
            self.console.print(f"\n[bold yellow]⚠ {len(found)} {title}[/bold yellow]")
            for item, why in found[:_SHOWN]:
                reason = why.split(". ")[0].rstrip(".")
                reason = reason if len(reason) <= _REASON else reason[: _REASON - 1] + "…"
                line = f"  {item['file']}:{item['line']}  {item['kind']}"
                self.console.print(f"{escape(line)}\n      [dim]{escape(reason)}[/dim]", soft_wrap=True)
            if len(found) > _SHOWN:
                self.console.print(f"  … and {len(found) - _SHOWN} more")
        where = f"All of them: {written_to}" if written_to else "All of them: add --report report.md"
        self.console.print(escape(where), soft_wrap=True)

    def fix_summary(self, changed_files: int, apply: bool, manual_findings: int = 0) -> None:
        if changed_files == 0:
            if manual_findings:
                plural = manual_findings != 1
                self.console.print(
                    f"[green]Nothing to auto-fix.[/green] [yellow]{manual_findings} manual-only finding"
                    f"{'s' if plural else ''} {'remain' if plural else 'remains'} — run `analyze` to see "
                    "them (support: \"manual rewrite\"); rewrites never touch these.[/yellow]"
                )
            else:
                self.console.print("[green]Nothing to fix — no non-portable SQL found.[/green]")
        elif apply:
            self.console.print(
                Panel.fit(f"[bold]{changed_files}[/bold] file(s) fixed", title="✔ rewrite complete", border_style="green")
            )
        else:
            self.console.print(
                Panel.fit(
                    f"[bold]{changed_files}[/bold] file(s) would change (--dry-run)\n"
                    "Re-run with [bold]--yes[/bold] to write changes to disk.",
                    title="⚠ dry run",
                    border_style="yellow",
                )
            )
