"""FileGroup/Scanner — drives the rules over the filesystem."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from dbt_portable.constants import CONFIDENCE_ORDER, SCAN_DIRS
from dbt_portable.findings import Finding, Match
from dbt_portable.function_probe import FunctionProber
from dbt_portable.incremental import build_incremental_strategy_rules
from dbt_portable.project import ProjectConfig
from dbt_portable.rules import (
    INCREMENTAL_PREDICATES_RULE,
    SOURCE_DATABASE_RULE,
    build_contract_data_type_rule,
    build_seed_column_type_rule,
    build_seed_missing_column_types_rules,
    build_source_external_location_rules,
    build_sql_rules,
)
from dbt_portable.rules_base import Rule
from dbt_portable.sql_detector import SqlDetector
from dbt_portable.type_probe import TypeProber


@dataclass(frozen=True)
class FileGroup:
    """One category of file this script scans: where to look, what suffixes
    count, and which rules apply. Adding a new file category means adding one
    FileGroup, not touching Scanner."""

    roots: list[str]
    suffixes: tuple[str, ...]
    rules: list[Rule]
    detector: SqlDetector | None = None


def _macro_confidence(config: ProjectConfig, source: str, target: str) -> Callable[[str], str]:
    """Confidence tier of a dbt macro for this pair: the weaker of its two sides."""

    @cache
    def _tiers(prober_class: type[FunctionProber] | type[TypeProber], dialect: str) -> dict[str, str]:
        return prober_class(config).confidence(dialect)

    def _confidence(macro: str) -> str:
        tiers: list[str] = []
        for dialect in (source, target):
            if macro in ("cast", "safe_cast"):
                tiers += _tiers(TypeProber, dialect).values()
            else:
                tiers.append(_tiers(FunctionProber, dialect)[macro])
        return min(tiers, key=CONFIDENCE_ORDER.index)

    return _confidence


def build_file_groups(
    config: ProjectConfig,
    target_dialect: str,
    hybrid: bool,
    dialect_input: str = "bigquery",
    prober: TypeProber | None = None,
) -> list[FileGroup]:
    """Probes dialect_input<->target_dialect types (one `dbt compile` run per
    dialect, cached by TypeProber) and builds the type-aware rules from the
    result. `dialect_input` is the *source* dialect the existing SQL/YAML is
    written in — `bigquery` by default (this repo's actual source dialect), but
    never assumed: pass `--dialect-input` to scan/fix SQL authored against a
    different source adapter."""
    prober = prober or TypeProber(config)
    bq_types, target_types = prober.get_pair(dialect_input, target_dialect)

    # Every dialect the project can run on, not just this pair: a strategy has to
    # work wherever the model is built.
    strategy_sql_rule, strategy_yml_rule = build_incremental_strategy_rules(
        [dialect_input, target_dialect, *config.dialects()]
    )
    # These rules hold a literal for one specific pair, wrong for any other.
    is_bigquery = dialect_input == "bigquery"
    is_bigquery_to_duckdb = is_bigquery and target_dialect == "duckdb"

    sql_rules = [*build_sql_rules(dialect_input, target_dialect), strategy_sql_rule]
    yml_rules = [
        build_contract_data_type_rule(bq_types, target_types, target_dialect, hybrid),
        *([SOURCE_DATABASE_RULE] if is_bigquery else []),
        *([*build_source_external_location_rules(), INCREMENTAL_PREDICATES_RULE] if is_bigquery_to_duckdb else []),
        strategy_yml_rule,
    ]
    seed_rules = [
        build_seed_column_type_rule(bq_types, target_types, target_dialect, hybrid),
        *(
            build_seed_missing_column_types_rules(bq_types, target_types, target_dialect, hybrid)
            if is_bigquery_to_duckdb
            else []
        ),
    ]
    detector = SqlDetector(dialect_input, target_dialect, _macro_confidence(config, dialect_input, target_dialect))

    return [
        FileGroup(roots=SCAN_DIRS, suffixes=(".sql",), rules=sql_rules, detector=detector),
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
        matches: list[Match] = [match for rule in group.rules for match in rule.find(text)]
        if group.detector:
            # When a rewrite rule covers the same construct, keep its finding: it
            # shows what `fix` will actually write.
            covered = {match.start for match in matches}
            matches += [match for match in group.detector.find(text) if match.start not in covered]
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
            for path in self._iter_group_files(group, paths):
                original = path.read_text(encoding="utf-8")
                updated = self._fix_text(original, group.rules)
                if updated != original:
                    changed.append((path, original, updated))
        return changed
