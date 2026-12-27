"""FileGroup/Scanner — drives the rules over the filesystem."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from dbt_portable.builtin_rules import BUILTIN_RULES, BuiltinContext
from dbt_portable.compile_check import compile_check, render_calls
from dbt_portable.constants import CONFIDENCE_ORDER, SCAN_DIRS
from dbt_portable.findings import Finding
from dbt_portable.function_probe import FunctionProber, macro_works
from dbt_portable.project import ProjectConfig
from dbt_portable.registry import registered_rules, registered_strategies
from dbt_portable.rules_base import Rule
from dbt_portable.sql_rewriter import Macro, SqlRewriter
from dbt_portable.type_probe import TypeProber
from dbt_portable.warehouse_types import WarehouseTypes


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
        broken = frozenset(d for d, (functions, _) in probes.items() if not macro_works(name, functions[name]["dbt_macro"], d))
        return Macro(
            works=not broken,
            broken=broken,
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
    rewrite_qualify: bool = False,
    known_types: WarehouseTypes | None = None,
) -> list[FileGroup]:
    """The rules for rewriting `source` SQL/YAML so that it runs on `targets`, next to
    `source` (`coexist`) or instead of it."""
    targets = [t for t in dict.fromkeys(targets) if t != source]
    if not targets:
        raise ValueError(f"No target dialect other than the source ('{source}')")
    context = BuiltinContext(
        source=source,
        targets=tuple(targets),
        coexist=coexist,
        config=config,
        prober=prober or TypeProber(config),
        macro=macro or probed_macros(config, [source, *targets]),
        compile_check=lambda rewrites: compile_check(config, rewrites),
        strategies=tuple(registered_strategies()),
        render_calls=lambda calls: render_calls(config, calls, targets[0]),
        rewrite_qualify=rewrite_qualify,
        known_types=known_types,
    )
    # Registered rules first: they see the text as `analyze` reported it.
    specs = [*registered_rules(), *BUILTIN_RULES]

    def _rules(kind: str) -> list[Rule]:
        rules = []
        for spec in specs:
            for rule in spec.build(context) if kind in spec.files else []:
                rule.name = spec.name
                rules.append(rule)
        return rules

    return [
        FileGroup(roots=SCAN_DIRS, suffixes=(".sql",), rules=_rules("sql")),
        # properties.yml files under models/ — where contract `data_type:` lives.
        # macros/ has no contract declarations, so unlike the SQL group this only
        # scans `models`, not all of SCAN_DIRS.
        FileGroup(roots=["models"], suffixes=(".yml", ".yaml"), rules=_rules("models_yml")),
        # seeds/*.yml — where `config.column_types.<col>:` lives.
        FileGroup(roots=["seeds"], suffixes=(".yml", ".yaml"), rules=_rules("seeds_yml")),
        # Project-wide `+incremental_strategy:`.
        FileGroup(roots=["dbt_project.yml"], suffixes=(".yml",), rules=_rules("project_yml")),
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

    def models(self, paths: list[Path] | None = None) -> list[Path]:
        """The SQL files of the models, among `paths`."""
        return self._iter_files(paths, ["models"], (".sql",))

    def _iter_group_files(self, group: FileGroup, paths: list[Path] | None) -> list[Path]:
        return self._iter_files(paths, group.roots, group.suffixes)

    @staticmethod
    def _find(path: Path, group: FileGroup) -> list[Finding]:
        text = path.read_text(encoding="utf-8")
        for rule in group.rules:
            rule.reading(path)
        matches = [(rule.name, match) for rule in group.rules for match in rule.find(text)]
        return [
            Finding(
                file=path,
                line=match.line,
                kind=match.kind,
                snippet=match.snippet,
                macro=match.macro,
                support=match.support,
                confidence=match.confidence,
                rule=name,
                dialects=match.dialects,
                evidence=match.evidence,
                column=match.start - (text.rfind("\n", 0, match.start) + 1) + 1 if match.start >= 0 else 0,
                end_line=match.line + match.snippet.rstrip("\n").count("\n"),
            )
            for name, match in sorted(matches, key=lambda named: named[1].line)
        ]

    def collect_findings(self, paths: list[Path] | None = None) -> tuple[list[Path], list[Finding]]:
        all_files: list[Path] = []
        findings: list[Finding] = []
        for group in self.groups:
            for path in self._iter_group_files(group, paths):
                all_files.append(path)
                findings.extend(self._find(path, group))
        return all_files, findings

    def expressions(self, paths: list[Path] | None = None) -> int:
        """The SQL expressions of these files, whether they needed something or not."""
        total = 0
        for group in self.groups:
            for rule in (r for r in group.rules if isinstance(r, SqlRewriter)):
                for path in self._iter_group_files(group, paths):
                    rule.reading(path)
                    total += rule.expressions(path.read_text(encoding="utf-8"))
        return total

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
                    rule.prepare_files(files)
            for path in files:
                original = path.read_text(encoding="utf-8")
                for rule in group.rules:
                    rule.reading(path)
                updated = self._fix_text(original, group.rules)
                if updated != original:
                    changed.append((path, original, updated))
        return changed
