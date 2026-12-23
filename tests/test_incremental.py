from __future__ import annotations

import importlib

import pytest

from dbt_portable.incremental import INCREMENTAL_STRATEGIES, build_incremental_strategy_rules


def find_sql(text, dialects):
    return build_incremental_strategy_rules(dialects)[0].find(text)


def find_yml(text, dialects):
    return build_incremental_strategy_rules(dialects)[1].find(text)


def test_unsupported_strategy_is_flagged_once_per_model():
    text = "{{ config(materialized='incremental', incremental_strategy='merge') }}"
    (match,) = find_sql(text, ["bigquery", "clickhouse"])
    assert (match.kind, match.macro) == ("incremental_strategy: merge", "not guaranteed on clickhouse")


def test_supported_or_computed_strategy_is_not_flagged():
    assert find_sql("{{ config(incremental_strategy='microbatch') }}", ["bigquery", "duckdb"]) == []
    computed = "{{ config(incremental_strategy=('merge' if target.type == 'bigquery' else 'append')) }}"
    assert find_sql(computed, ["bigquery", "clickhouse"]) == []


@pytest.mark.parametrize("line", ["incremental_strategy: merge", "    +incremental_strategy: 'merge'  # note"])
def test_yaml_forms(line):
    assert len(find_yml(line, ["clickhouse"])) == 1


def test_unknown_dialect_is_not_assumed_to_work():
    (match,) = find_yml("incremental_strategy: append", ["vertica"])
    assert match.macro == "not guaranteed on vertica (support unknown)"


@pytest.mark.parametrize(
    ("dialect", "adapter"),
    [("snowflake", "SnowflakeAdapter"), ("trino", "TrinoAdapter"), ("postgres", "PostgresAdapter")],
)
def test_table_matches_the_installed_adapter(dialect, adapter):
    impl = pytest.importorskip(f"dbt.adapters.{dialect}.impl")
    assert set(getattr(impl, adapter).valid_incremental_strategies(None)) == INCREMENTAL_STRATEGIES[dialect]


def test_table_matches_the_installed_duckdb_adapter():
    pytest.importorskip("dbt.adapters.duckdb.impl")
    base = importlib.import_module("dbt.adapters.duckdb.constants").DUCKDB_BASE_INCREMENTAL_STRATEGIES
    assert {*base, "merge", "microbatch"} == INCREMENTAL_STRATEGIES["duckdb"]
