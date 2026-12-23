"""Flags incremental strategies an adapter in scope doesn't support."""

from __future__ import annotations

import re
from collections.abc import Iterable

from dbt_portable.constants import CONFIDENCE_SQLGLOT, SUPPORT_CONFIG_WARNING
from dbt_portable.rules_base import RegexRule, Rule

# Strategies each adapter accepts, read from the adapter packages themselves:
# `valid_incremental_strategies()` for snowflake/trino/duckdb/postgres, the
# validation macro for bigquery, `calculate_incremental_strategy` for clickhouse.
# One entry per dialect, never per pair. A dialect missing here is reported as
# unknown, not assumed to work.
INCREMENTAL_STRATEGIES: dict[str, frozenset[str]] = {
    "bigquery": frozenset({"merge", "insert_overwrite", "microbatch"}),
    "clickhouse": frozenset({"legacy", "append", "delete_insert", "delete+insert", "insert_overwrite", "microbatch"}),
    # merge and microbatch need DuckDB 1.4 or later.
    "duckdb": frozenset({"append", "delete+insert", "merge", "microbatch"}),
    "postgres": frozenset({"append", "delete+insert", "merge", "microbatch"}),
    "snowflake": frozenset({"append", "delete+insert", "insert_overwrite", "merge", "microbatch"}),
    "trino": frozenset({"append", "delete+insert", "merge", "microbatch"}),
}

# A strategy computed with Jinja is not a literal, so neither pattern matches it.
_SQL_PATTERN = re.compile(r"\bincremental_strategy\s*=\s*(?P<q>['\"])(?P<strategy>[\w+]+)(?P=q)\s*(?=[,)])")
_YAML_PATTERN = re.compile(
    r"^[ \t]*\+?incremental_strategy:[ \t]*(?P<q>['\"]?)(?P<strategy>[\w+]+)(?P=q)[ \t]*(?:#.*)?$", re.MULTILINE
)


def build_incremental_strategy_rules(dialects: Iterable[str]) -> tuple[Rule, Rule]:
    """(rule for .sql files, rule for .yml files)"""
    in_scope = sorted(set(dialects))

    def _unsupported(strategy: str) -> list[str]:
        return [d for d in in_scope if strategy not in INCREMENTAL_STRATEGIES.get(d, frozenset())]

    def _describe(m: re.Match) -> str:
        return "not guaranteed on " + ", ".join(
            d if d in INCREMENTAL_STRATEGIES else f"{d} (support unknown)" for d in _unsupported(m.group("strategy"))
        )

    def _rule(pattern: re.Pattern) -> Rule:
        return RegexRule(
            pattern=pattern,
            kind=lambda m: f"incremental_strategy: {m.group('strategy')}",
            describe=_describe,
            support=SUPPORT_CONFIG_WARNING,
            confidence=CONFIDENCE_SQLGLOT,
            fixable=False,
            applies=lambda m: bool(_unsupported(m.group("strategy"))),
        )

    return _rule(_SQL_PATTERN), _rule(_YAML_PATTERN)
