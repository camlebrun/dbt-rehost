"""Every built-in rule: what it is, which files it reads and how to build it.

The scanner builds its rules from this list and `rules list` prints it, so a rule
can't run without being listed.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property

from dbt_portable import warehouse_types
from dbt_portable.catalog import column_types
from dbt_portable.constants import (
    CONFIDENCE_COMPILE,
    CONFIDENCE_RUN,
    CONFIDENCE_SQLGLOT,
    SUPPORT_CONFIG_WARNING,
    SUPPORT_NATIVE,
    SUPPORT_NO_MACRO,
    SUPPORT_TARGET_TERNARY,
)
from dbt_portable.incremental import APPENDS_BY_DEFAULT, MissingStrategyRule, build_incremental_strategy_rules, sets_a_strategy
from dbt_portable.jinja_strings import JinjaStringRule
from dbt_portable.partitions import build_partition_rules
from dbt_portable.project import ProjectConfig
from dbt_portable.rules import (
    build_contract_data_type_rule,
    build_incremental_predicates_rule,
    build_jinja_rules,
    build_other_contract_types_rules,
    build_seed_column_type_rules,
    build_seed_missing_column_types_rules,
    build_source_database_rule,
    build_source_external_location_rules,
    build_undefined_database_rule,
)
from dbt_portable.rules_base import Rule, RuleContext, RuleSpec, Strategy
from dbt_portable.sql_rewriter import CompileCheck, Macro, RenderCalls, SqlRewriter
from dbt_portable.type_probe import TypeProber
from dbt_portable.warehouse_types import WarehouseTypes


@dataclass(frozen=True)
class BuiltinContext(RuleContext):
    config: ProjectConfig
    prober: TypeProber
    macro: Callable[[str], Macro]
    compile_check: CompileCheck
    strategies: tuple[Strategy, ...] = ()
    render_calls: RenderCalls | None = None
    #: `coexist --rewrite-qualify`.
    rewrite_qualify: bool = False
    #: What the command read in the source. None: only what is in the file.
    known_types: WarehouseTypes | None = None

    @cached_property
    def source_types(self) -> dict[str, str]:
        return self.prober.get(self.source)

    @cached_property
    def target_types(self) -> dict[str, dict[str, str]]:
        return {t: self.prober.get(t) for t in self.targets}

    @property
    def bigquery_to_duckdb(self) -> bool:
        return self.source == "bigquery" and "duckdb" in self.targets

    def strategy_rules(self) -> tuple[Rule, Rule]:
        # Every dialect the project can run on, not just these: a strategy has to work
        # wherever the model is built.
        return build_incremental_strategy_rules([self.source, *self.targets, *self.config.dialects()])

    def missing_strategy(self, yml: bool) -> list[Rule]:
        if not APPENDS_BY_DEFAULT.intersection(self.targets):
            return []
        return [MissingStrategyRule(self.targets, self.coexist, sets_a_strategy(self.config.project_dir), yml)]


def _sql_expressions(c: BuiltinContext) -> list[Rule]:
    project_dir = c.config.project_dir
    known = c.known_types or (warehouse_types.load(project_dir, c.source) if project_dir else None)
    return [
        SqlRewriter(
            c.source,
            c.targets,
            c.macro,
            c.coexist,
            c.compile_check,
            c.strategies,
            c.render_calls,
            types=column_types(project_dir, c.source) if project_dir else {},
            model_types=known.of if known else lambda path: None,
            rewrite_qualify=c.rewrite_qualify,
        )
    ]


def _seed_column_types(c: BuiltinContext) -> list[Rule]:
    return build_seed_column_type_rules(c.source_types, c.target_types, c.coexist)


BUILTIN_RULES: tuple[RuleSpec, ...] = (
    RuleSpec(
        "sql-expressions",
        ("sql",),
        "per finding: dbt macro, sqlglot, hand-written rewrite, or report only",
        "per finding: the least verified dialect involved",
        _sql_expressions,
    ),
    RuleSpec(
        "jinja-repairs",
        ("sql",),
        "per finding: native macro or hand-written rewrite, auto-fixed",
        f"{CONFIDENCE_COMPILE} or {CONFIDENCE_SQLGLOT}, per pattern",
        lambda c: build_jinja_rules(c.source, list(c.targets), c.coexist),
    ),
    RuleSpec(
        "sql-in-jinja-string",
        ("sql",),
        SUPPORT_NO_MACRO,
        CONFIDENCE_SQLGLOT,
        lambda c: [JinjaStringRule(c.source, c.targets)],
    ),
    RuleSpec(
        "incremental-strategy-sql",
        ("sql",),
        SUPPORT_CONFIG_WARNING,
        CONFIDENCE_SQLGLOT,
        lambda c: [c.strategy_rules()[0]],
    ),
    RuleSpec(
        "missing-strategy-sql",
        ("sql",),
        SUPPORT_TARGET_TERNARY,
        CONFIDENCE_RUN,
        lambda c: c.missing_strategy(yml=False),
    ),
    RuleSpec(
        "missing-strategy-yml",
        ("models_yml", "project_yml"),
        SUPPORT_TARGET_TERNARY,
        CONFIDENCE_RUN,
        lambda c: c.missing_strategy(yml=True),
    ),
    RuleSpec(
        "partition-by-sql",
        ("sql",),
        SUPPORT_TARGET_TERNARY,
        CONFIDENCE_RUN,
        lambda c: build_partition_rules(c.targets, c.coexist)[0] if c.source == "bigquery" else [],
    ),
    RuleSpec(
        "partition-by-yml",
        ("models_yml", "project_yml"),
        SUPPORT_CONFIG_WARNING,
        CONFIDENCE_RUN,
        lambda c: build_partition_rules(c.targets, c.coexist)[1] if c.source == "bigquery" else [],
    ),
    RuleSpec(
        "contract-data-type",
        ("models_yml",),
        SUPPORT_TARGET_TERNARY,
        CONFIDENCE_COMPILE,
        lambda c: [build_contract_data_type_rule(c.source_types, c.target_types, c.source, c.coexist)],
    ),
    RuleSpec(
        "contract-other-types",
        ("models_yml",),
        "per finding: auto-fixed, or report only when sqlglot has no equivalent",
        CONFIDENCE_SQLGLOT,
        lambda c: build_other_contract_types_rules(c.source, list(c.targets), c.coexist) if c.source == "bigquery" else [],
    ),
    RuleSpec(
        "source-database",
        ("models_yml",),
        SUPPORT_TARGET_TERNARY,
        CONFIDENCE_COMPILE,
        lambda c: [
            build_source_database_rule(c.source, c.coexist),
            *([build_undefined_database_rule()] if "clickhouse" in c.targets else []),
        ],
    ),
    RuleSpec(
        "incremental-strategy-yml",
        ("models_yml", "project_yml"),
        SUPPORT_CONFIG_WARNING,
        CONFIDENCE_SQLGLOT,
        lambda c: [c.strategy_rules()[1]],
    ),
    RuleSpec(
        "source-external-location",
        ("models_yml",),
        SUPPORT_TARGET_TERNARY,
        CONFIDENCE_COMPILE,
        lambda c: build_source_external_location_rules(c.coexist) if c.bigquery_to_duckdb else [],
    ),
    RuleSpec(
        "incremental-predicates",
        ("models_yml",),
        SUPPORT_TARGET_TERNARY,
        CONFIDENCE_COMPILE,
        lambda c: [build_incremental_predicates_rule(c.coexist)] if c.bigquery_to_duckdb else [],
    ),
    RuleSpec("seed-column-types", ("seeds_yml",), SUPPORT_TARGET_TERNARY, CONFIDENCE_COMPILE, _seed_column_types),
    RuleSpec(
        "seed-missing-column-types",
        ("seeds_yml",),
        SUPPORT_TARGET_TERNARY,
        CONFIDENCE_COMPILE,
        lambda c: build_seed_missing_column_types_rules(c.coexist)
        if c.source == "bigquery" and c.targets == ("duckdb",)
        else [],
    ),
    # Compares a model with its contract, so it needs both files at once and can't be a
    # Rule: cli.py runs contract_consistency.py itself. Listed because it reports too.
    RuleSpec("contract-consistency", ("sql", "models_yml"), SUPPORT_NATIVE, CONFIDENCE_SQLGLOT, lambda c: []),
)
