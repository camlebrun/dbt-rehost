"""Audit dbt SQL/YAML that isn't portable across warehouse dialects, and rewrite it.

Type and function mappings are resolved by compiling, never hand-typed (see
type_probe.py and function_probe.py). The dbt project comes from `--project-dir`
(default: cwd), never hardcoded (see project.py).

Subcommands:
  analyze         Write a report of what isn't portable, as Markdown and JSON.
  coexist         Rewrite so that the source and every target dialect keep working.
  migrate         Rewrite for one target dialect only, dropping the source.
  diff            Write what coexist or migrate would change to a Markdown file.
  verify          Fail if any dialect's compiled SQL changed since the last check.
  types           Read the types of the columns in the source database.
  probe-types     Force-refresh the probed type-map cache for a dialect.
  probe-functions Force-refresh the probed function-map cache for a dialect.
  doctor          Validate the project's environment (adapters installed, profiles resolvable).
  init            Scaffold dbt_portable.yml for the project.
  dialects        List dialects resolvable for the project.
  rules           List every rule, built-in and registered by the project.

No command writes macro files into the project's macros/ (see registry.py).

Examples:
  dbt-portable analyze
  dbt-portable types --dialect-input bigquery
  dbt-portable coexist --dry-run
  dbt-portable coexist --target duckdb --target clickhouse --yes
  dbt-portable migrate --dialect-input bigquery --target snowflake --yes
  dbt-portable diff --mode migrate --target snowflake --out report.md
  dbt-portable verify --update
"""

from __future__ import annotations

import argparse
import difflib
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import yaml
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from dbt_portable import audit, contract_consistency, verify, warehouse_types
from dbt_portable.builtin_rules import BUILTIN_RULES
from dbt_portable.constants import (
    CAST_TYPE_CANDIDATES,
    FUNCTION_MAP_CACHE_PATH,
    SUPPORT_MANUAL,
    SUPPORT_NO_MACRO,
    TYPE_MAP_CACHE_PATH,
)
from dbt_portable.converted import parse_on_target
from dbt_portable.findings import Finding
from dbt_portable.function_probe import FUNCTION_CANDIDATES, FunctionProber
from dbt_portable.project import (
    CONFIG_FILENAME,
    DIALECTS_REQUIRING_CONNECTOR,
    ProjectConfig,
    ProjectConfigError,
    load_project_config,
    resolve_project_dir,
)
from dbt_portable.registry import load_rule_files, registered_rules, registered_strategies
from dbt_portable.report import Reporter
from dbt_portable.scanner import Scanner, build_file_groups
from dbt_portable.type_probe import TypeProber
from dbt_portable.warehouse_types import WarehouseTypes

try:
    from rich_argparse import RichHelpFormatter as HelpFormatter
except ImportError:  # pragma: no cover
    HelpFormatter = argparse.RawDescriptionHelpFormatter


def resolve_targets(config: ProjectConfig, source: str, targets: list[str] | None) -> list[str]:
    """`--target` values, or every other dialect in the project's profiles."""
    resolved = [t for t in dict.fromkeys(targets or config.dialects()) if t != source]
    if not resolved:
        raise ProjectConfigError(
            f"No target dialect other than the source ('{source}'). Pass --target, or set --dialect-input to the "
            "dialect the project is written in."
        )
    return resolved


def model_paths(config: ProjectConfig, names: list[str]) -> list[Path]:
    """The files of these models: `<name>.sql`, and `<name>.yml` if it has its own."""
    files = sorted((config.project_dir / "models").rglob("*"))
    known = sorted({f.stem for f in files if f.suffix == ".sql"})
    paths = []
    for name in (n.removesuffix(".sql") for n in names):
        if name not in known:
            close = difflib.get_close_matches(name, known, n=3) or known[:10]
            raise ProjectConfigError(f"No model named '{name}' in models/. Did you mean: {', '.join(close) or 'none found'}?")
        paths += [f for f in files if f.stem.removeprefix("_") == name and f.suffix in (".sql", ".yml", ".yaml")]
    return paths


def _checks_contracts(source: str, targets: list[str]) -> bool:
    # Every check in contract_consistency.py was established on this pair, and what it writes
    # has no `target.type` condition: another target would lose the decimals of a `decimal`.
    return source == "bigquery" and set(targets) - {source} == {"duckdb"}


def _model_sql_files(config: ProjectConfig, files: list[Path]) -> list[Path]:
    return [f for f in files if f.suffix == ".sql" and config.project_dir / "models" in f.parents]


def cmd_analyze(
    config: ProjectConfig, out: Path, paths: list[Path] | None, source: str, targets: list[str], types: WarehouseTypes
) -> int:
    scanner = Scanner(build_file_groups(config, targets, coexist=True, source=source, known_types=types), config.project_dir)
    reporter = Reporter(config.project_dir)

    files, findings = scanner.collect_findings(paths)
    if _checks_contracts(source, targets):
        findings.extend(contract_consistency.collect(_model_sql_files(config, files), config.project_dir / "macros"))

    if findings:
        reporter.render_findings_table(findings)
    else:
        reporter.console.print("[green]No non-portable SQL found.[/green]")

    report = audit.build(
        command="analyze",
        project_dir=config.project_dir,
        source=source,
        targets=targets,
        files=files,
        findings=findings,
        expressions=scanner.expressions(paths),
        types=types,
    )
    markdown, _ = audit.write(out, report)
    reporter.analyze_summary(markdown, files, findings)
    return 0


def compute_changes(
    config: ProjectConfig,
    source: str,
    targets: list[str],
    coexist: bool,
    paths: list[Path] | None,
    types: WarehouseTypes,
    rewrite_qualify: bool = False,
) -> tuple[audit.Changes, list[Path], list[Finding]]:
    """((path, original, updated) for each file to change, files scanned, findings).
    Nothing is on disk yet, so the findings are those of the original files."""
    groups = build_file_groups(config, targets, coexist, source, rewrite_qualify=rewrite_qualify, known_types=types)
    scanner = Scanner(groups, config.project_dir)
    changed = scanner.fix_all(paths)
    files, findings = scanner.collect_findings(paths)
    if not _checks_contracts(source, targets):
        return changed, files, findings
    findings.extend(contract_consistency.collect(_model_sql_files(config, files), config.project_dir / "macros"))

    # Nothing is on disk yet: contract_consistency has to work on the pending text, or
    # whichever is written second to the same file would undo the first.
    original_by_path = {path: original for path, original, _ in changed}
    updated_by_path = {path: updated for path, _, updated in changed}
    for path, original, updated in contract_consistency.apply_fixes(
        _model_sql_files(config, files), config.project_dir / "macros", text_overrides=dict(updated_by_path)
    ):
        original_by_path.setdefault(path, original)
        updated_by_path[path] = updated
    return [(path, original_by_path[path], updated) for path, updated in updated_by_path.items()], files, findings


def cmd_rewrite(
    config: ProjectConfig,
    source: str,
    targets: list[str],
    coexist: bool,
    apply: bool,
    paths: list[Path] | None,
    types: WarehouseTypes,
    report_path: Path | None = None,
    rewrite_qualify: bool = False,
) -> int:
    reporter = Reporter(config.project_dir)
    changed, files, findings = compute_changes(config, source, targets, coexist, paths, types, rewrite_qualify)
    # Before anything is written: it is about the SQL of the source.
    groups = build_file_groups(config, targets, coexist, source, known_types=types) if report_path else []
    expressions = Scanner(groups, config.project_dir).expressions(paths)
    for path, original, updated in changed:
        reporter.render_diff(path, original, updated)
        if apply:
            path.write_text(updated, encoding="utf-8")
    manual = sum(f.support in (SUPPORT_MANUAL, SUPPORT_NO_MACRO) for f in findings)
    reporter.fix_summary(len(changed), apply, manual_findings=manual)
    on_target = None if coexist else parse_on_target(config, targets[0], changed)
    if on_target:
        reporter.on_target(targets[0], on_target)
    report = audit.build(
        command="coexist" if coexist else "migrate",
        project_dir=config.project_dir,
        source=source,
        targets=targets,
        files=files,
        findings=findings,
        changes=changed,
        applied=apply,
        on_target=on_target,
        expressions=expressions,
        types=types,
    )
    written_to = ""
    if report_path:
        markdown, data = audit.write(report_path, report)
        reporter.console.print(f"[bold]Report written to:[/bold] {escape(str(markdown))} and {escape(data.name)}")
        written_to = str(markdown)
    reporter.what_is_left(report, written_to)
    return 0


def cmd_diff(
    config: ProjectConfig,
    out: Path,
    source: str,
    targets: list[str],
    coexist: bool,
    paths: list[Path] | None,
    types: WarehouseTypes,
    rewrite_qualify: bool = False,
) -> int:
    reporter = Reporter(config.project_dir)
    changed, files, findings = compute_changes(config, source, targets, coexist, paths, types, rewrite_qualify)
    mode = "coexist" if coexist else "migrate"
    reporter.write_diff(out, f"dbt-portable {mode}: {source} to {', '.join(targets)}", changed)
    reporter.console.print(f"[bold]{len(changed)}[/bold] file(s) would change. Diff written to: {out}")
    report = audit.build(
        command="diff", project_dir=config.project_dir, source=source, targets=targets, files=files, findings=findings,
        changes=changed,
    )  # fmt: skip
    reporter.what_is_left(report)
    return 0


def cmd_verify(config: ProjectConfig, dialects: list[str] | None, update: bool) -> int:
    console = Console()
    failed = False
    for dialect in dialects or config.dialects():
        compiled = verify.compile_project(config, dialect)
        if update:
            verify.save(config, dialect, compiled)
            console.print(f"[green]✔[/green] {dialect}: {len(compiled)} compiled file(s) saved as verified")
            continue
        drifts = verify.drifts(config, dialect, compiled)
        if drifts is None:
            failed = True
            console.print(f"[red]✘[/red] {dialect}: never verified, run `dbt-portable verify --update` and commit the result")
        elif drifts:
            failed = True
            console.print(f"[red]✘[/red] {dialect}: {len(drifts)} compiled file(s) changed")
            for drift in drifts:
                console.print(f"[bold]{escape(drift.path)}[/bold]")
                console.print(escape(drift.diff))
        else:
            console.print(f"[green]✔[/green] {dialect}: no change")
    return 1 if failed else 0


def cmd_types(config: ProjectConfig, source: str, models: list[str] | None) -> int:
    console = Console()
    outcome = warehouse_types.read(config, source, models)
    if not outcome.models:
        for path, reason in sorted(outcome.failures.items()):
            console.print(f"[yellow]![/yellow] {escape(path)}: {escape(reason)}")
        console.print(
            f"[red]No type was read[/red], and nothing was written. Check that:\n"
            f"  - the project is written in {source}: --dialect-input is the dialect of its SQL today, not the one you go to;\n"
            f"  - its models are built there: dbt build --target {config.resolve_target_name(source)}"
        )
        return 1
    table = Table(title=f"Types read in {source}", show_lines=bool(models))
    table.add_column("Model", style="cyan", overflow="fold")
    if models:
        table.add_column("Column")
        table.add_column(f"Type in {source}", style="yellow", overflow="fold")
    table.add_column("Used as" if models else "Columns known", style="green")
    for path, entry in sorted(outcome.models.items()):
        known = warehouse_types.kinds(entry, source)
        if not models:
            table.add_row(escape(path), f"{len(known)} of {len(entry['columns'])}")
        for name, types in entry["columns"].items() if models else ():
            table.add_row(escape(path), escape(name), escape(" or ".join(types)), known.get(name, "[yellow]unknown[/yellow]"))
    console.print(table)
    for path, reason in sorted(outcome.failures.items()):
        console.print(f"[yellow]![/yellow] {escape(path)}: types unknown, {escape(reason)}")
    console.print(f"[bold]Written to:[/bold] {warehouse_types.TYPES_FILE}. No row was read.")
    return 0


def _read_types(
    config: ProjectConfig, source: str, paths: list[Path] | None, *, write: bool, offline: bool, timeout: float
) -> WarehouseTypes:
    console = Console(stderr=True)

    def announce(missing: int) -> None:
        console.print(f"Reading the types of {missing} model(s) in {source}. No row is read, --no-types skips it.")

    files = Scanner([], config.project_dir).models(paths)
    types = warehouse_types.for_command(
        config, source, files, write=write, offline=offline, timeout=timeout, before_asking=announce
    )
    if types.unknown:
        console.print(f"[yellow]Types unknown for {len(types.unknown)} of {len(types.asked)} model(s):[/yellow]")
        models_of: dict[str, list[str]] = {}
        for path, reason in types.unknown.items():
            models_of.setdefault(reason, []).append(Path(path).stem)
        for reason, models in models_of.items():
            more = f" and {len(models) - 5} more" if len(models) > 5 else ""
            console.print(f"  - {escape(', '.join(models[:5]))}{more}: {escape(reason)}")
        console.print(f"What depends on them is left by hand. {escape(types.to_do)}")
    return types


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
        "[dim]Note: 'float64' isn't probed. dbt.type_float() is a 4-byte FLOAT on DuckDB, and a bare "
        "`decimal` drops decimals there and on Snowflake, Trino and ClickHouse: these get an 8-byte double.[/dim]"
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


def cmd_rules_list() -> int:
    table = Table(title="Rules", show_lines=True)
    table.add_column("Rule", style="cyan", overflow="fold")
    table.add_column("Origin", style="magenta", overflow="fold")
    table.add_column("Applies to", overflow="fold")
    table.add_column("Support", style="bold")
    table.add_column("Confidence", style="green")
    for spec in [*BUILTIN_RULES, *registered_rules()]:
        table.add_row(*map(escape, (spec.name, spec.origin, ", ".join(spec.files), spec.support, spec.confidence)))
    for strategy in registered_strategies():
        table.add_row(
            *map(escape, (strategy.name, strategy.origin, "sql (rewrite only)", strategy.support, strategy.confidence))
        )
    Console().print(table)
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


def _add_targets_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--target",
        action="append",
        dest="targets",
        help="Dialect the project must also run on. Repeat it for several (default: every other dialect in profiles.yml)",
    )


def _add_paths_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "paths",
        type=Path,
        nargs="*",
        help="Specific .sql/.yml files or directories (default: the whole project)",
    )
    parser.add_argument(
        "-m",
        "--model",
        action="append",
        dest="models",
        metavar="NAME",
        help="Only this model, by name (fct_orders). Repeat it for several",
    )


def _add_types_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--no-types",
        action="store_true",
        help="Don't connect to the source to read the types of the columns. Those already read are still used",
    )
    parser.add_argument(
        "--types-timeout",
        type=_seconds,
        default=warehouse_types.TIMEOUT,
        metavar="SECONDS",
        help="How long to wait for these types before going on without them (default: %(default)g)",
    )


def _seconds(text: str) -> float:
    value = float(text)
    if not 0 < value < float("inf"):
        raise argparse.ArgumentTypeError("must be more than 0")
    return value


def _add_rewrite_qualify_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--rewrite-qualify",
        action="store_true",
        help="With coexist, write QUALIFY as a subquery when a target doesn't have it. The source runs the new SQL too",
    )


def _add_write_arguments(parser: argparse.ArgumentParser) -> None:
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Print the proposed diff without writing to disk.")
    mode.add_argument("--yes", action="store_true", help="Write the rewritten files to disk.")
    parser.add_argument(
        "--report",
        type=Path,
        help="Also write a full report, as Markdown and as JSON (report.md gives report.json too). Works with --dry-run",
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
            "Audit dbt SQL/YAML that isn't portable across warehouse dialects, and rewrite it "
            "with dbt's cross-database macros or, failing that, sqlglot."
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
        metavar="{analyze,coexist,migrate,diff,verify,types,probe-types,probe-functions,doctor,init,dialects,rules}",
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
        help="Path of the report, written as Markdown and as JSON (default: <project-dir>/docs/cross_database_portability.md)",
    )
    _add_targets_argument(analyze_parser)
    _add_dialect_input_argument(analyze_parser)
    _add_paths_argument(analyze_parser)
    _add_types_arguments(analyze_parser)

    coexist_parser = subparsers.add_parser(
        "coexist",
        help="Rewrite so that the source and every target dialect keep working",
        description="Rewrite non-portable SQL/YAML so that the same files run on the source and on every target dialect.",
        formatter_class=HelpFormatter,
        parents=[project_dir_parser],
    )
    _add_write_arguments(coexist_parser)
    _add_targets_argument(coexist_parser)
    _add_dialect_input_argument(coexist_parser)
    _add_paths_argument(coexist_parser)
    _add_types_arguments(coexist_parser)
    _add_rewrite_qualify_argument(coexist_parser)

    migrate_parser = subparsers.add_parser(
        "migrate",
        help="Rewrite for one target dialect only, dropping the source",
        description="One-way cutover: rewrite non-portable SQL/YAML for a single target dialect, without keeping the source's.",
        formatter_class=HelpFormatter,
        parents=[project_dir_parser],
    )
    _add_write_arguments(migrate_parser)
    migrate_parser.add_argument("--target", required=True, help="Dialect to move the project to.")
    _add_dialect_input_argument(migrate_parser)
    _add_paths_argument(migrate_parser)
    _add_types_arguments(migrate_parser)

    diff_parser = subparsers.add_parser(
        "diff",
        help="Write what coexist or migrate would change to a Markdown file",
        description="Write a Markdown source-vs-fixed diff, without touching the project's files.",
        formatter_class=HelpFormatter,
        parents=[project_dir_parser],
    )
    diff_parser.add_argument("--out", type=Path, required=True, help="Markdown file to write.")
    diff_parser.add_argument("--mode", choices=("coexist", "migrate"), default="coexist", help="(default: %(default)s)")
    _add_targets_argument(diff_parser)
    _add_dialect_input_argument(diff_parser)
    _add_paths_argument(diff_parser)
    _add_types_arguments(diff_parser)
    _add_rewrite_qualify_argument(diff_parser)

    verify_parser = subparsers.add_parser(
        "verify",
        help="Fail if any dialect's compiled SQL changed since the last check",
        description=(
            "Compile the project on every dialect and compare with the last verified state, kept in "
            f"{verify.VERIFIED_DIR}. Exits non-zero on any difference, so it can run in CI."
        ),
        formatter_class=HelpFormatter,
        parents=[project_dir_parser],
    )
    verify_parser.add_argument("--update", action="store_true", help="Save the current compiled SQL as the verified state.")
    verify_parser.add_argument(
        "--dialect", action="append", dest="dialects", help="Only this dialect; repeatable (default: all of profiles.yml)"
    )

    types_parser = subparsers.add_parser(
        "types",
        help="Read the types of the columns in the source database, for analyze and migrate",
        description=(
            "Ask the source database for the types of the inputs, CTEs and result of each model, and keep them in "
            f"{warehouse_types.TYPES_FILE}. The models must be built there. No row is read."
        ),
        formatter_class=HelpFormatter,
        parents=[project_dir_parser],
    )
    _add_dialect_input_argument(types_parser)
    types_parser.add_argument(
        "-m",
        "--model",
        action="append",
        dest="models",
        metavar="NAME",
        help="Only this model, and show each of its columns. Repeat it for several",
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

    rules_parser = subparsers.add_parser(
        "rules",
        help="Show every rule, built-in and registered by the project",
        description="Show every rule with its support level and how sure its findings are.",
        formatter_class=HelpFormatter,
        parents=[project_dir_parser],
    )
    rules_subparsers = rules_parser.add_subparsers(dest="rules_command", required=True, metavar="{list}")
    rules_subparsers.add_parser(
        "list",
        help="List built-in and registered rules",
        formatter_class=HelpFormatter,
        parents=[project_dir_parser],
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if argv is None else argv
    after = zip(["", *arguments], arguments, strict=False)
    words = [word for before, word in after if not word.startswith("-") and before != "--project-dir"]
    if words[:1] == ["fix"]:
        Console(stderr=True).print(
            "[bold red]✘[/bold red] `fix` was replaced in 0.3.0: use `migrate --target X` to leave a warehouse, or `coexist` "
            "(it was `fix --hybrid`) to run on both."
        )
        return 2
    parser = build_parser()
    args = parser.parse_args(argv)
    rewrite_qualify = getattr(args, "rewrite_qualify", False)
    if rewrite_qualify and args.command == "diff" and args.mode == "migrate":
        parser.error("--rewrite-qualify is for coexist: migrate already rewrites QUALIFY")

    try:
        project_dir = resolve_project_dir(getattr(args, "project_dir", None))
        config = load_project_config(project_dir)

        if args.command in ("analyze", "coexist", "migrate", "diff", "rules"):
            load_rule_files(config.rule_files)
        if args.command in ("analyze", "coexist", "migrate", "diff"):
            source = args.dialect_input
            paths = [*args.paths, *model_paths(config, args.models or [])] or None
            requested = [args.target] if args.command == "migrate" else args.targets
            targets = resolve_targets(config, source, requested)
            write = getattr(args, "yes", False)
            types = _read_types(config, source, paths, write=write, offline=args.no_types, timeout=args.types_timeout)
            if args.command == "analyze":
                out = args.out or config.project_dir / "docs" / "cross_database_portability.md"
                return cmd_analyze(config, out, paths, source, targets, types)
            if args.command == "diff":
                return cmd_diff(config, args.out, source, targets, args.mode == "coexist", paths, types, rewrite_qualify)
            coexist = args.command == "coexist"
            return cmd_rewrite(config, source, targets, coexist, args.yes, paths, types, args.report, rewrite_qualify)
        if args.command == "verify":
            return cmd_verify(config, args.dialects, args.update)
        if args.command == "types":
            names = [n.removesuffix(".sql") for n in args.models or []]
            model_paths(config, names)  # an unknown name is an error, with the close ones
            return cmd_types(config, args.dialect_input, names or None)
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
        if args.command == "rules" and args.rules_command == "list":
            return cmd_rules_list()
    except Exception as exc:  # noqa: BLE001
        Console(stderr=True).print(f"[bold red]✘ error:[/bold red] {exc}")
        return 1

    parser.print_help()
    return 1
