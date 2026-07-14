"""Audit and fix BigQuery-only SQL/YAML that isn't portable to other dbt adapters.

Scans models/ and macros/ for SQL that relies on BigQuery-specific syntax
(hardcoded cast types, double-quoted string literals, bare CURRENT_DATE()
calls, CONCAT(...) calls) and models/**/*.yml contract `data_type:`/seed
`column_types:` declarations, and either reports the findings or rewrites them
to dbt-core's native cross-database macros:
https://docs.getdbt.com/reference/dbt-jinja-functions/cross-database-macros

Every BigQuery<->target literal-type mapping used by the rules (see rules.py)
is resolved by compiling, never hand-typed — see type_probe.TypeProber and
openspec/changes/duckdb-contract-type-portability/adr-type-mapping-strategy.md.

Subcommands:
  analyze      Scan the repo and write a Markdown report of non-portable SQL.
  fix          Rewrite the matches found by `analyze` in place (dry run by default).
  probe-types  Force-refresh the probed type-map cache for a dialect.

Examples:
  uv run python -m scripts.cross_database_portability analyze
  uv run python -m scripts.cross_database_portability analyze --target duckdb
  uv run python -m scripts.cross_database_portability fix --target duckdb --dry-run
  uv run python -m scripts.cross_database_portability fix --target duckdb --yes
  uv run python -m scripts.cross_database_portability fix --target duckdb --no-hybrid --yes
  uv run python -m scripts.cross_database_portability probe-types --target duckdb
"""

from __future__ import annotations

import argparse
from pathlib import Path

from rich.console import Console
from rich.table import Table

from scripts.cross_database_portability import contract_consistency
from scripts.cross_database_portability.constants import (
    CAST_TYPE_CANDIDATES,
    FUNCTION_MAP_CACHE_PATH,
    REPO_ROOT,
    SUPPORT_MANUAL,
    TYPE_MAP_CACHE_PATH,
)
from scripts.cross_database_portability.function_probe import FUNCTION_CANDIDATES, FunctionProber
from scripts.cross_database_portability.report import Reporter
from scripts.cross_database_portability.scanner import Scanner, build_file_groups
from scripts.cross_database_portability.type_probe import TypeProber

try:
    from rich_argparse import RichHelpFormatter as HelpFormatter
except ImportError:  # pragma: no cover
    HelpFormatter = argparse.RawDescriptionHelpFormatter


def cmd_analyze(out: Path, paths: list[Path] | None, target: str, hybrid: bool, dialect_input: str) -> int:
    scanner = Scanner(build_file_groups(target, hybrid, dialect_input))
    reporter = Reporter()

    files, findings = scanner.collect_findings(paths)
    sql_files = [f for f in files if f.suffix == ".sql" and REPO_ROOT / "models" in f.parents]
    findings.extend(contract_consistency.collect(sql_files))

    if findings:
        reporter.render_findings_table(findings)
    else:
        reporter.console.print("[green]No non-portable SQL found.[/green]")

    reporter.write_report(out, files, findings)
    reporter.analyze_summary(out, files, findings)
    return 0


def cmd_fix(apply: bool, paths: list[Path] | None, target: str, hybrid: bool, dialect_input: str) -> int:
    scanner = Scanner(build_file_groups(target, hybrid, dialect_input))
    reporter = Reporter()

    changed = scanner.fix_all(paths)
    # `scanner.fix_all`'s output isn't written to disk yet at this point — pass
    # it as text_overrides so contract_consistency computes its diff against
    # that pending state, not a stale on-disk read. Without this, writing both
    # change sets to the same path (e.g. a model both rules.py and
    # contract_consistency touch) has whichever is written second clobber the
    # first's changes, since each would otherwise be an independent diff
    # against the same stale original.
    pending_text = {path: updated for path, _, updated in changed}
    files, findings = scanner.collect_findings(paths)
    sql_files = [f for f in files if f.suffix == ".sql" and REPO_ROOT / "models" in f.parents]
    cc_changed = contract_consistency.apply_fixes(sql_files, text_overrides=pending_text)

    original_by_path = {path: original for path, original, _ in changed}
    updated_by_path = {path: updated for path, _, updated in changed}
    for path, original, updated in cc_changed:
        original_by_path.setdefault(path, original)
        updated_by_path[path] = updated
    changed = [(path, original_by_path[path], updated_by_path[path]) for path in updated_by_path]

    for path, original, updated in changed:
        reporter.render_diff(path, original, updated)
        if apply:
            path.write_text(updated, encoding="utf-8")

    # `findings` here comes from a stale (pre-fix) scan of on-disk files —
    # cheaper than re-scanning post-fix text, and correct specifically for
    # this count: a SUPPORT_MANUAL finding is never touched by `fix` (by
    # design — `fixable=False`), so whatever's SUPPORT_MANUAL before the fix
    # pass is still SUPPORT_MANUAL after it. Every other support level gets
    # auto-fixed, so it's not double-counted as "still needs attention".
    manual_findings = [f for f in findings if f.support == SUPPORT_MANUAL]
    reporter.fix_summary(len(changed), apply, manual_findings=len(manual_findings))
    return 0


def cmd_probe_types(target: str, dialect_input: str) -> int:
    reporter = Reporter()
    input_types, target_types = TypeProber().get_pair(dialect_input, target, force=True)

    table = Table(title=f"Probed types: {dialect_input} <-> {target}", show_lines=True)
    table.add_column("Abstract type", style="cyan")
    table.add_column(dialect_input, style="yellow")
    table.add_column(target, style="green")
    for name in CAST_TYPE_CANDIDATES:
        table.add_row(name, input_types[name], target_types[name])
    reporter.console.print(table)
    reporter.console.print(
        "[dim]Note: 'float64' isn't actually probed like the other rows above — "
        "CAST_TYPE_CANDIDATES['float64'] is the static literal 'decimal', not a "
        "dbt.type_*() macro call, so both columns just reflect that literal back. "
        "dbt.type_float()/dbt.type_numeric() were measured (real execution, not "
        "compile-only) to render a *different width* per adapter (DuckDB's "
        "type_float() is a 4-byte FLOAT; other adapters' type_float()/type_numeric() "
        "can render an 8-byte DOUBLE or a different fixed scale) — no single one of "
        "those macros is a safe universal choice, so float64 is deliberately routed "
        "around probing entirely. See docs/cross_database_portability_learnings.md "
        "and constants.py's CAST_TYPE_CANDIDATES comment for the full measurement.[/dim]"
    )
    reporter.console.print(f"[bold]Cache written to:[/bold] {TYPE_MAP_CACHE_PATH.relative_to(REPO_ROOT)}")
    return 0


def cmd_probe_functions(target: str, dialect_input: str) -> int:
    reporter = Reporter()
    input_functions, target_functions = FunctionProber().get_pair(dialect_input, target, force=True)

    table = Table(title=f"Probed functions: {dialect_input} <-> {target}", show_lines=True)
    table.add_column("Macro", style="cyan")
    table.add_column(f"{dialect_input} (dbt macro)", style="yellow")
    table.add_column(f"{target} (dbt macro)", style="green")
    table.add_column(f"{target} (sqlglot)", style="magenta")
    for name in FUNCTION_CANDIDATES:
        table.add_row(
            name,
            input_functions[name].get("dbt_macro", ""),
            target_functions[name].get("dbt_macro", ""),
            target_functions.get(name, {}).get("sqlglot", ""),
        )
    reporter.console.print(table)
    reporter.console.print(f"[bold]Cache written to:[/bold] {FUNCTION_MAP_CACHE_PATH.relative_to(REPO_ROOT)}")
    return 0


def _add_target_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--target",
        default="duckdb",
        help="Adapter dialect to resolve source types/functions against, via `dbt compile --target` (default: %(default)s)",
    )


def _add_dialect_input_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--dialect-input",
        default="bigquery",
        help=(
            "Source adapter dialect the existing SQL/YAML is written in — never assumed to be "
            "bigquery beyond this default (default: %(default)s)"
        ),
    )


def _add_hybrid_argument(parser: argparse.ArgumentParser) -> None:
    hybrid_group = parser.add_mutually_exclusive_group()
    hybrid_group.add_argument(
        "--hybrid",
        dest="hybrid",
        action="store_true",
        default=True,
        help="Rewrite contract/seed type literals as a target.type ternary, keeping BigQuery working too (default).",
    )
    hybrid_group.add_argument(
        "--no-hybrid",
        dest="hybrid",
        action="store_false",
        help="Rewrite contract/seed type literals to the resolved --target literal only (one-way cutover).",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.cross_database_portability",
        description=(
            "Audit and fix BigQuery-only SQL/YAML in models/ and macros/ that isn't "
            "portable to another dbt adapter, by rewriting it to use dbt-core's native "
            "cross-database macros. All BigQuery<->target type literals are resolved by "
            "compiling (dbt compile --target <dialect>), never hand-typed."
        ),
        formatter_class=HelpFormatter,
    )
    subparsers = parser.add_subparsers(
        dest="command", required=True, metavar="{analyze,fix,probe-types,probe-functions}"
    )

    analyze_parser = subparsers.add_parser(
        "analyze",
        help="Scan for non-portable SQL and write a Markdown report",
        description="Scan models/ and macros/ for non-portable SQL and write a Markdown report.",
        formatter_class=HelpFormatter,
    )
    analyze_parser.add_argument(
        "--out",
        type=Path,
        default=REPO_ROOT / "docs" / "cross_database_portability.md",
        help="Path to write the Markdown report (default: %(default)s)",
    )
    _add_target_argument(analyze_parser)
    _add_dialect_input_argument(analyze_parser)
    _add_hybrid_argument(analyze_parser)
    analyze_parser.add_argument(
        "paths",
        type=Path,
        nargs="*",
        help="Specific .sql/.yml files or directories to scan (default: all of models/ and macros/)",
    )

    fix_parser = subparsers.add_parser(
        "fix",
        help="Rewrite non-portable SQL to use dbt cross-database macros",
        description="Rewrite non-portable SQL in models/ and macros/ to use dbt cross-database macros.",
        formatter_class=HelpFormatter,
    )
    fix_mode = fix_parser.add_mutually_exclusive_group(required=True)
    fix_mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the proposed diff for every match without writing to disk.",
    )
    fix_mode.add_argument(
        "--yes",
        action="store_true",
        help="Write the rewritten SQL to disk.",
    )
    _add_target_argument(fix_parser)
    _add_dialect_input_argument(fix_parser)
    _add_hybrid_argument(fix_parser)
    fix_parser.add_argument(
        "paths",
        type=Path,
        nargs="*",
        help="Specific .sql/.yml files or directories to fix (default: all of models/ and macros/)",
    )

    probe_types_parser = subparsers.add_parser(
        "probe-types",
        help="Force-refresh the probed type-map cache (scripts/type_map.json)",
        description=(
            "Compile the probe model against `--dialect-input` and `--target` (dbt compile, no "
            "warehouse execution) and print/cache the resolved literal types."
        ),
        formatter_class=HelpFormatter,
    )
    _add_target_argument(probe_types_parser)
    _add_dialect_input_argument(probe_types_parser)

    probe_functions_parser = subparsers.add_parser(
        "probe-functions",
        help="Force-refresh the probed function-map cache (scripts/function_map.json)",
        description=(
            "Compile the probe model against `--dialect-input` and `--target` for every dbt "
            "cross-database function macro (not just types), cross-checked independently via "
            "sqlglot, and print/cache the resolved rendered calls."
        ),
        formatter_class=HelpFormatter,
    )
    _add_target_argument(probe_functions_parser)
    _add_dialect_input_argument(probe_functions_parser)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "analyze":
            return cmd_analyze(args.out, args.paths or None, args.target, args.hybrid, args.dialect_input)
        if args.command == "fix":
            return cmd_fix(
                apply=args.yes,
                paths=args.paths or None,
                target=args.target,
                hybrid=args.hybrid,
                dialect_input=args.dialect_input,
            )
        if args.command == "probe-types":
            return cmd_probe_types(args.target, args.dialect_input)
        if args.command == "probe-functions":
            return cmd_probe_functions(args.target, args.dialect_input)
    except Exception as exc:  # noqa: BLE001
        Console(stderr=True).print(f"[bold red]✘ error:[/bold red] {exc}")
        return 1

    parser.print_help()
    return 1
