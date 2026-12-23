"""FileGroup/Scanner — drives the rules over the filesystem."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from dbt_portable.compile_check import compile_check
from dbt_portable.constants import CONFIDENCE_ORDER, SCAN_DIRS
from dbt_portable.findings import Finding
from dbt_portable.function_probe import FunctionProber, macro_works
from dbt_portable.incremental import build_incremental_strategy_rules
from dbt_portable.project import ProjectConfig
from dbt_portable.rules import (
    build_contract_data_type_rule,
    build_incremental_predicates_rule,
    build_jinja_rules,
    build_seed_column_type_rule,
    build_seed_missing_column_types_rules,
    build_source_database_rule,
    build_source_external_location_rules,
)
from dbt_portable.rules_base import Rule
from dbt_portable.sql_rewriter import Macro, SqlRewriter
from dbt_portable.type_probe import TypeProber


@dataclass(frozen=True)
class FileGroup:
    """One category of file this script scans: where to look, what suffixes
    count, and which rules apply. Adding a new file category means adding one
    FileGroup, not touching Scanner."""

    roots: list[str]
    suffixes: tuple[str, ...]
    rules: list[Rule]


def probed_macros(config: ProjectConfig, dialects: list[str]) -> Callable[[str], Macro]:
    """What probing says about each dbt macro on every one of `dialects`. Probed on
    first use, so a project without such SQL compiles nothing."""

    @cache
    def _probe(dialect: str) -> tuple[dict, dict[str, str]]:
        prober = FunctionProber(config)
        return prober.get(dialect), prober.confidence(dialect)

    @cache
    def _macro(name: str) -> Macro:
        probes = {d: _probe(d) for d in dialects}
        return Macro(
            works=all(macro_works(name, functions[name]["dbt_macro"], d) for d, (functions, _) in probes.items()),
            confidence=min((tiers[name] for _, tiers in probes.values()), key=CONFIDENCE_ORDER.index),
        )

    return _macro


def build_file_groups(
    config: ProjectConfig,
    targets: list[str],
    coexist: bool,
    source: str = "bigquery",
    prober: TypeProber | None = None,
    macro: Callable[[str], Macro] | None = None,
) -> list[FileGroup]:
    """The rules for rewriting `source` SQL/YAML so that it runs on `targets`, next to
    `source` (`coexist`) or instead of it."""
    targets = [t for t in dict.fromkeys(targets) if t != source]
    if not targets:
        raise ValueError(f"No target dialect other than the source ('{source}')")
    prober = prober or TypeProber(config)
    source_types = prober.get(source)
    target_types = {t: prober.get(t) for t in targets}

    # Every dialect the project can run on, not just these: a strategy has to work
    # wherever the model is built.
    strategy_sql_rule, strategy_yml_rule = build_incremental_strategy_rules([source, *targets, *config.dialects()])
    bigquery_to_duckdb = source == "bigquery" and "duckdb" in targets

    sql_rules: list[Rule] = [
        SqlRewriter(
            source,
            targets,
            macro or probed_macros(config, [source, *targets]),
            coexist,
            compile_check=lambda rewrites: compile_check(config, rewrites),
        ),
        *build_jinja_rules(source, targets, coexist),
        strategy_sql_rule,
    ]
    yml_rules: list[Rule] = [
        build_contract_data_type_rule(source_types, target_types, source, coexist),
        build_source_database_rule(source, coexist),
        strategy_yml_rule,
    ]
    if bigquery_to_duckdb:
        yml_rules += [*build_source_external_location_rules(coexist), build_incremental_predicates_rule(coexist)]
    seed_rule = build_seed_column_type_rule(source_types, target_types, coexist)
    seed_rules: list[Rule] = [seed_rule] if seed_rule else []
    if source == "bigquery" and targets == ["duckdb"]:
        seed_rules += build_seed_missing_column_types_rules(coexist)

    return [
        FileGroup(roots=SCAN_DIRS, suffixes=(".sql",), rules=sql_rules),
        # properties.yml files under models/ — where contract `data_type:` lives.
        # macros/ has no contract declarations, so unlike the SQL group this only
        # scans `models`, not all of SCAN_DIRS.
        FileGroup(roots=["models"], suffixes=(".yml", ".yaml"), rules=yml_rules),
        # seeds/*.yml — where `config.column_types.<col>:` lives.
        FileGroup(roots=["seeds"], suffixes=(".yml", ".yaml"), rules=seed_rules),
        # Project-wide `+incremental_strategy:`.
        FileGroup(roots=["dbt_project.yml"], suffixes=(".yml",), rules=[strategy_yml_rule]),
    ]


class Scanner:
    def __init__(self, groups: list[FileGroup], project_dir: Path) -> None:
        self.groups = groups
        self.project_dir = project_dir

    @staticmethod
    def _matching_files(directory: Path, suffixes: tuple[str, ...]) -> list[Path]:
        """Every file under `directory` with a matching suffix, walking the tree
        once regardless of how many suffixes are being matched (a `.rglob()` per
        suffix would re-descend the whole tree once per suffix). `directory` can
        also be a single file."""
        if directory.is_file():
            return [directory] if directory.suffix in suffixes else []
        return [p for p in directory.rglob("*") if p.suffix in suffixes]

    def _iter_files(self, paths: list[Path] | None, roots: list[str], suffixes: tuple[str, ...]) -> list[Path]:
        if not paths:
            files: list[Path] = []
            for root in roots:
                files.extend(self._matching_files(self.project_dir / root, suffixes))
            return sorted(set(files))

        # `paths` is intersected with `roots`, never used in place of them: a
        # FileGroup's `roots` is which files its own rules are meant to run
        # on (e.g. the seed-column-types group only makes sense for `seeds/`)
        # — an explicit CLI path list scopes *which of those* to scan, it
        # doesn't grant every group license to scan every path. Without this,
        # passing `models/ macros/ seeds/` together makes every group walk
        # all three dirs regardless of its own `roots`, so an unrelated
        # group's rules can match content outside their intended scope and
        # silently clobber another group's fix for the same file (confirmed:
        # the seed group's column-type rule matched `data_type: string` in a
        # model's contract yml once `seeds/` widened its scan to `models/`).
        root_dirs = [(self.project_dir / root).resolve() for root in roots]

        def _within_roots(f: Path) -> bool:
            return any(f == root_dir or root_dir in f.parents for root_dir in root_dirs)

        files = []
        for p in paths:
            resolved = p if p.is_absolute() else self.project_dir / p
            if resolved.is_dir():
                files.extend(f for f in self._matching_files(resolved, suffixes) if _within_roots(f))
            elif resolved.suffix in suffixes and _within_roots(resolved):
                files.append(resolved)
        return sorted(set(files))

    def _iter_group_files(self, group: FileGroup, paths: list[Path] | None) -> list[Path]:
        return self._iter_files(paths, group.roots, group.suffixes)

    @staticmethod
    def _find(path: Path, group: FileGroup) -> list[Finding]:
        text = path.read_text(encoding="utf-8")
        matches = [match for rule in group.rules for match in rule.find(text)]
        return [
            Finding(
                file=path,
                line=match.line,
                kind=match.kind,
                snippet=match.snippet,
                macro=match.macro,
                support=match.support,
                confidence=match.confidence,
            )
            for match in sorted(matches, key=lambda match: match.line)
        ]

    def collect_findings(self, paths: list[Path] | None = None) -> tuple[list[Path], list[Finding]]:
        all_files: list[Path] = []
        findings: list[Finding] = []
        for group in self.groups:
            for path in self._iter_group_files(group, paths):
                all_files.append(path)
                findings.extend(self._find(path, group))
        return all_files, findings

    @staticmethod
    def _fix_text(text: str, rules: list[Rule]) -> str:
        for rule in rules:
            text = rule.fix(text)
        return text

    def fix_all(self, paths: list[Path] | None = None) -> list[tuple[Path, str, str]]:
        """Every (path, original, updated) whose content actually changed."""
        changed: list[tuple[Path, str, str]] = []
        for group in self.groups:
            files = self._iter_group_files(group, paths)
            for rule in group.rules:
                if isinstance(rule, SqlRewriter):
                    rule.prepare(path.read_text(encoding="utf-8") for path in files)
            for path in files:
                original = path.read_text(encoding="utf-8")
                updated = self._fix_text(original, group.rules)
                if updated != original:
                    changed.append((path, original, updated))
        return changed
