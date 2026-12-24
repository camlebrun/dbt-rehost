from __future__ import annotations

import importlib

import pytest

from dbt_portable.constants import SUPPORT_CONFIG_WARNING
from dbt_portable.incremental import (
    INCREMENTAL_STRATEGIES,
    MissingStrategyRule,
    build_incremental_strategy_rules,
    sets_a_strategy,
)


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


def missing(coexist=False, elsewhere=False, yml=False, targets=("trino",)):
    return MissingStrategyRule(targets, coexist, elsewhere, yml)


CONFIG = "{{ config(materialized='incremental', unique_key=['a', 'b']) }}"


def test_trino_would_append_without_a_strategy():
    fixed = missing().fix(CONFIG)
    assert fixed == "{{ config(materialized='incremental', incremental_strategy='merge', unique_key=['a', 'b']) }}"
    assert missing().find(fixed) == [] and missing().fix(fixed) == fixed
    only_trino = "incremental_strategy=('merge' if target.type == 'trino' else none), "
    assert only_trino in missing(coexist=True, targets=("duckdb", "trino")).fix(CONFIG)
    assert missing(targets=("duckdb",)).find(CONFIG) == []


@pytest.mark.parametrize(
    "text",
    [
        "{{ config(materialized='incremental') }}",
        "{{ config(materialized='incremental', unique_key='a', incremental_strategy='append') }}",
        "{% snapshot s %}{{ config(unique_key='a', strategy='check') }}{% endsnapshot %}",
        "{{ config(materialized='table', unique_key='a') }}",
        "{# " + CONFIG + " #}",
    ],
)
def test_no_strategy_is_missing(text):
    assert missing().find(text) == []


def test_a_strategy_that_may_come_from_elsewhere_is_only_reported(tmp_path):
    (tmp_path / "dbt_project.yml").write_text("models:\n  +incremental_strategy: append\n", encoding="utf-8")
    assert sets_a_strategy(tmp_path)
    (match,) = missing(elsewhere=True).find(CONFIG)
    assert match.support == SUPPORT_CONFIG_WARNING and missing(elsewhere=True).fix(CONFIG) == CONFIG
    # Materialized somewhere else: whether it is incremental isn't known here.
    unknown = "{{ config(unique_key='a') }}"
    assert missing().find(unknown)[0].support == SUPPORT_CONFIG_WARNING and missing().fix(unknown) == unknown


def test_missing_strategy_in_yaml():
    text = "    config:\n      materialized: incremental\n      unique_key: a\n"
    fixed = "    config:\n      materialized: incremental\n      incremental_strategy: merge\n      unique_key: a\n"
    assert missing(yml=True).fix(text) == fixed and missing(yml=True).find(fixed) == []
    assert missing(yml=True).find("    config:\n      materialized: table\n      unique_key: a\n") == []
