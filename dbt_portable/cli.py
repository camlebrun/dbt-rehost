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

The target dbt project is resolved from `--project-dir` (default: cwd), never
hardcoded — see project.py and
openspec/changes/dialect-config/design.md.

Subcommands:
  analyze         Scan the repo and write a Markdown report of non-portable SQL.
  fix             Rewrite the matches found by `analyze` in place (dry run by default).
  probe-types     Force-refresh the probed type-map cache for a dialect.
  probe-functions Force-refresh the probed function-map cache for a dialect.
  doctor          Validate the resolved project's environment (adapters installed, profiles resolvable).
  init            Scaffold dbt_portable.yml for the resolved project.
  dialects        List dialects resolvable for the resolved project.

Examples:
  dbt-portable analyze
  dbt-portable analyze --target duckdb
  dbt-portable fix --target duckdb --dry-run
  dbt-portable fix --target duckdb --yes
  dbt-portable fix --target duckdb --no-hybrid --yes
  dbt-portable probe-types --target duckdb
  dbt-portable doctor
  dbt-portable init
  dbt-portable dialects list
  dbt-portable --project-dir /path/to/other/project analyze
"""

from __future__ import annotations

import argparse
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import yaml
from rich.console import Console
from rich.table import Table

from dbt_portable import contract_consistency
from dbt_portable.constants import (
    CAST_TYPE_CANDIDATES,
    FUNCTION_MAP_CACHE_PATH,
    SUPPORT_MANUAL,
    SUPPORT_NO_MACRO,
    TYPE_MAP_CACHE_PATH,
)
from dbt_portable.function_probe import FUNCTION_CANDIDATES, FunctionProber
from dbt_portable.project import (
    CONFIG_FILENAME,
    DIALECTS_REQUIRING_CONNECTOR,
    ProjectConfig,
    ProjectConfigError,
    load_project_config,
    resolve_project_dir,
)
from dbt_portable.report import Reporter
from dbt_portable.scanner import Scanner, build_file_groups
from dbt_portable.type_probe import TypeProber

try:
    from rich_argparse import RichHelpFormatter as HelpFormatter
except ImportError:  # pragma: no cover
    HelpFormatter = argparse.RawDescriptionHelpFormatter


def cmd_analyze(config: ProjectConfig, out: Path, paths: list[Path] | None, target: str, hybrid: bool, dialect_input: str) -> int:
    scanner = Scanner(build_file_groups(config, target, hybrid, dialect_input), config.project_dir)
    reporter = Reporter(config.project_dir)

    files, findings = scanner.collect_findings(paths)
    sql_files = [f for f in files if f.suffix == ".sql" and config.project_dir / "models" in f.parents]
    findings.extend(contract_consistency.collect(sql_files, config.project_dir / "macros"))

    if findings:
        reporter.render_findings_table(findings)
    else:
        reporter.console.print("[green]No non-portable SQL found.[/green]")

    reporter.write_report(out, files, findings)
    reporter.analyze_summary(out, files, findings)
    return 0


def cmd_fix(config: ProjectConfig, apply: bool, paths: list[Path] | None, target: str, hybrid: bool, dialect_input: str) -> int:
    scanner = Scanner(build_file_groups(config, target, hybrid, dialect_input), config.project_dir)
    reporter = Reporter(config.project_dir)
    macros_dir = config.project_dir / "macros"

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
    sql_files = [f for f in files if f.suffix == ".sql" and config.project_dir / "models" in f.parents]
    cc_changed = contract_consistency.apply_fixes(sql_files, macros_dir, text_overrides=pending_text)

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
    manual_findings = [f for f in findings if f.support in (SUPPORT_MANUAL, SUPPORT_NO_MACRO)]
    reporter.fix_summary(len(changed), apply, manual_findings=len(manual_findings))
    return 0


def cmd_probe_types(config: ProjectConfig, target: str, dialect_input: str) -> int:
    reporter = Reporter(config.project_dir)
    prober = TypeProber(config)
    input_types, target_types = prober.get_pair(dialect_input, target, force=True)
    input_confidence, target_confidence = prober.confidence(dialect_input), prober.confidence(target)

    table = Table(title=f"Probed types: {dialect_input} <-> {target}", show_lines=True)
    table.add_column("Abstract type", style="cyan")
    table.add_column(dialect_input, style="yellow")
    table.add_column(target, style="green")
    table.add_column(f"Confidence ({dialect_input} / {target})", style="magenta")
    for name in CAST_TYPE_CANDIDATES:
        table.add_row(name, input_types[name], target_types[name], f"{input_confidence[name]} / {target_confidence[name]}")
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
    reporter.console.print(f"[bold]Cache written to:[/bold] {TYPE_MAP_CACHE_PATH}")
    return 0


def cmd_probe_functions(config: ProjectConfig, target: str, dialect_input: str) -> int:
    reporter = Reporter(config.project_dir)
    prober = FunctionProber(config)
    input_functions, target_functions = prober.get_pair(dialect_input, target, force=True)
    input_confidence, target_confidence = prober.confidence(dialect_input), prober.confidence(target)

    table = Table(title=f"Probed functions: {dialect_input} <-> {target}", show_lines=True)
    table.add_column("Macro", style="cyan")
    table.add_column(f"{dialect_input} (dbt macro)", style="yellow")
    table.add_column(f"{target} (dbt macro)", style="green")
    table.add_column(f"{target} (sqlglot)", style="magenta")
    table.add_column(f"Confidence ({dialect_input} / {target})", style="blue")
    for name in FUNCTION_CANDIDATES:
        table.add_row(
            name,
            input_functions[name].get("dbt_macro", ""),
            target_functions[name].get("dbt_macro", ""),
            target_functions.get(name, {}).get("sqlglot", ""),
            f"{input_confidence[name]} / {target_confidence[name]}",
        )
    reporter.console.print(table)
    reporter.console.print(f"[bold]Cache written to:[/bold] {FUNCTION_MAP_CACHE_PATH}")
    return 0


def cmd_doctor(config: ProjectConfig) -> int:
    """Validate the resolved project's environment: every profiles.yml output's
    adapter package is installed, and dialects requiring a connector have one
    configured — reported here rather than deferred to a later, more confusing
    `analyze`/`probe` failure."""
    console = Console()
    console.print(f"[bold]Project:[/bold] {config.project_dir}")
    console.print(f"[bold]Profile:[/bold] {config.profile_name}")

    ok = True
    for target_name, output in sorted(config.profile_outputs.items()):
        dialect = output.get("type")
        if not dialect:
            console.print(f"[red]✘[/red] output '{target_name}' has no `type:`")
            ok = False
            continue
        dist_name = f"dbt-{dialect}"
        try:
            adapter_version = version(dist_name)
        except PackageNotFoundError:
            console.print(f"[red]✘[/red] output '{target_name}' (type: {dialect}): adapter '{dist_name}' not installed")
            ok = False
            continue
        console.print(f"[green]✔[/green] output '{target_name}' (type: {dialect}): {dist_name} {adapter_version}")

        if dialect in DIALECTS_REQUIRING_CONNECTOR:
            try:
                connector = config.require_connector(dialect)
                console.print(f"  [green]✔[/green] connector configured: {connector}")
            except ProjectConfigError as exc:
                console.print(f"  [red]✘[/red] {exc}")
                ok = False

    if ok:
        console.print("[bold green]Environment OK.[/bold green]")
        return 0
    console.print("[bold red]Environment has issues — see above.[/bold red]")
    return 1


def cmd_init(config: ProjectConfig, force: bool) -> int:
    """Scaffold dbt_portable.yml for the resolved project: dialects in scope
    (from profiles.yml) and an empty per-dialect connector slot for any
    dialect that requires one, so a user has something to fill in rather than
    hand-authoring the file from scratch."""
    console = Console()
    config_path = config.project_dir / CONFIG_FILENAME
    if config_path.exists() and not force:
        console.print(f"[yellow]{config_path} already exists — pass --force to overwrite.[/yellow]")
        return 1

    dialects = config.dialects()
    connectors = {d: "" for d in dialects if d in DIALECTS_REQUIRING_CONNECTOR}
    scaffold = {"dialects": dialects, "connectors": connectors}
    config_path.write_text(yaml.safe_dump(scaffold, sort_keys=False), encoding="utf-8")
    console.print(f"[bold green]Wrote {config_path}[/bold green]")
    if connectors:
        console.print(
            f"[yellow]Fill in `connectors:` for {', '.join(sorted(connectors))} before probing those dialects.[/yellow]"
        )
    return 0


def cmd_dialects_list(config: ProjectConfig) -> int:
    console = Console()
    dialects = config.dialects()
    table = Table(title=f"Dialects resolvable for {config.project_dir}")
    table.add_column("Dialect", style="cyan")
    table.add_column("Connector", style="green")
    for dialect in dialects:
        table.add_row(dialect, config.connector_for(dialect) or "")
    console.print(table)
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
    # Shared by every subparser so `--project-dir` can be passed either before
    # or after the subcommand name (argparse subparsers don't inherit options
    # defined only on the top-level parser).
    project_dir_parser = argparse.ArgumentParser(add_help=False)
    project_dir_parser.add_argument(
        "--project-dir",
        # SUPPRESS (not None): both the top-level parser and every subparser
        # include this shared parent, so both would set `project_dir` in the
        # namespace. Without SUPPRESS, a subparser that itself didn't receive
        # --project-dir still writes its own `default=None` into the
        # namespace *after* the top-level parser already set it, silently
        # discarding `--project-dir X analyze` in favor of None.
        default=argparse.SUPPRESS,
        help="Root of the target dbt project — where dbt_project.yml/profiles.yml live (default: cwd).",
    )

    parser = argparse.ArgumentParser(
        prog="dbt-portable",
        description=(
            "Audit and fix BigQuery-only SQL/YAML in models/ and macros/ that isn't "
            "portable to another dbt adapter, by rewriting it to use dbt-core's native "
            "cross-database macros. All BigQuery<->target type literals are resolved by "
            "compiling (dbt compile --target <dialect>), never hand-typed."
        ),
        formatter_class=HelpFormatter,
        parents=[project_dir_parser],
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {version('dbt-portable')}",
    )
    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
        metavar="{analyze,fix,probe-types,probe-functions,doctor,init,dialects}",
    )

    analyze_parser = subparsers.add_parser(
        "analyze",
        help="Scan for non-portable SQL and write a Markdown report",
        description="Scan models/ and macros/ for non-portable SQL and write a Markdown report.",
        formatter_class=HelpFormatter,
        parents=[project_dir_parser],
    )
    analyze_parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Path to write the Markdown report (default: <project-dir>/docs/cross_database_portability.md)",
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
        parents=[project_dir_parser],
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
        help="Force-refresh the probed type-map cache (dbt_portable/type_map.json)",
        description=(
            "Compile the probe model against `--dialect-input` and `--target` (dbt compile, no "
            "warehouse execution) and print/cache the resolved literal types."
        ),
        formatter_class=HelpFormatter,
        parents=[project_dir_parser],
    )
    _add_target_argument(probe_types_parser)
    _add_dialect_input_argument(probe_types_parser)

    probe_functions_parser = subparsers.add_parser(
        "probe-functions",
        help="Force-refresh the probed function-map cache (dbt_portable/function_map.json)",
        description=(
            "Compile the probe model against `--dialect-input` and `--target` for every dbt "
            "cross-database function macro (not just types), cross-checked independently via "
            "sqlglot, and print/cache the resolved rendered calls."
        ),
        formatter_class=HelpFormatter,
        parents=[project_dir_parser],
    )
    _add_target_argument(probe_functions_parser)
    _add_dialect_input_argument(probe_functions_parser)

    subparsers.add_parser(
        "doctor",
        help="Validate the resolved project's environment (adapters installed, profiles resolvable)",
        description="Check every profiles.yml output has its adapter installed and required connectors configured.",
        formatter_class=HelpFormatter,
        parents=[project_dir_parser],
    )

    init_parser = subparsers.add_parser(
        "init",
        help="Scaffold dbt_portable.yml for the resolved project",
        description="Write a dbt_portable.yml scaffold (dialects in scope, per-dialect connector) for the resolved project.",
        formatter_class=HelpFormatter,
        parents=[project_dir_parser],
    )
    init_parser.add_argument("--force", action="store_true", help="Overwrite an existing dbt_portable.yml.")

    dialects_parser = subparsers.add_parser(
        "dialects",
        help="Show dialects resolvable for the resolved project",
        description="Show every dialect resolvable for --project-dir (i.e. every profiles.yml output's type:).",
        formatter_class=HelpFormatter,
        parents=[project_dir_parser],
    )
    dialects_subparsers = dialects_parser.add_subparsers(dest="dialects_command", required=True, metavar="{list}")
    dialects_subparsers.add_parser(
        "list",
        help="List dialects resolvable for the resolved project",
        formatter_class=HelpFormatter,
        parents=[project_dir_parser],
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        project_dir = resolve_project_dir(getattr(args, "project_dir", None))
        config = load_project_config(project_dir)

        if args.command == "analyze":
            out = args.out or config.project_dir / "docs" / "cross_database_portability.md"
            return cmd_analyze(config, out, args.paths or None, args.target, args.hybrid, args.dialect_input)
        if args.command == "fix":
            return cmd_fix(
                config,
                apply=args.yes,
                paths=args.paths or None,
                target=args.target,
                hybrid=args.hybrid,
                dialect_input=args.dialect_input,
            )
        if args.command == "probe-types":
            return cmd_probe_types(config, args.target, args.dialect_input)
        if args.command == "probe-functions":
            return cmd_probe_functions(config, args.target, args.dialect_input)
        if args.command == "doctor":
            return cmd_doctor(config)
        if args.command == "init":
            return cmd_init(config, args.force)
        if args.command == "dialects" and args.dialects_command == "list":
            return cmd_dialects_list(config)
    except Exception as exc:  # noqa: BLE001
        Console(stderr=True).print(f"[bold red]✘ error:[/bold red] {exc}")
        return 1

    parser.print_help()
    return 1
