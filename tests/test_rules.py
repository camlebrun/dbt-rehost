from __future__ import annotations

import pytest
import yaml

from dbt_portable.rules import (
    build_contract_data_type_rule,
    build_decimal_division_rule,
    build_incremental_predicates_rule,
    build_jinja_rules,
    build_seed_column_type_rule,
    build_seed_missing_column_types_rules,
    build_source_database_rule,
    build_source_external_location_rules,
)


def contract(source="bigquery", coexist=True, targets=None):
    targets = targets or {"duckdb": {"int64": "bigint"}}
    return build_contract_data_type_rule({"int64": "int64"}, targets, source, coexist)


def test_contract_coexist_keeps_the_source():
    fixed = contract().fix("      data_type: int64")
    assert fixed == "      data_type: \"{{ 'bigint' if target.type == 'duckdb' else 'int64' }}\""


def test_contract_coexist_with_several_targets():
    rule = contract(targets={"trino": {"int64": "bigint"}, "clickhouse": {"int64": "Int64"}}, source="snowflake")
    fixed = rule.fix("data_type: int64")
    expected = "{{ 'bigint' if target.type == 'trino' else 'Int64' if target.type == 'clickhouse' else 'int64' }}"
    assert yaml.safe_load(fixed) == {"data_type": expected}


def test_contract_migrate_drops_the_source():
    assert contract(coexist=False).fix("data_type: int64") == "data_type: bigint"


def test_contract_reads_the_source_dialects_own_literals():
    rule = build_contract_data_type_rule({"string": "TEXT"}, {"trino": {"string": "VARCHAR"}}, "snowflake", True)
    assert "'VARCHAR' if target.type == 'trino' else 'TEXT'" in rule.fix("data_type: text")


def test_seed_type_is_rewritten_from_either_side():
    rule = build_seed_column_type_rule({"int64": "int64"}, {"duckdb": {"int64": "bigint"}}, True)
    for literal in ("int64", "bigint"):
        assert "'bigint' if target.type == 'duckdb' else 'int64'" in rule.fix(f"  id: {literal}")


def test_seed_rule_is_absent_when_literals_agree():
    assert build_seed_column_type_rule({"int64": "bigint"}, {"duckdb": {"int64": "BIGINT"}}, True) is None


def test_missing_seed_column_types_are_inserted():
    rules = build_seed_missing_column_types_rules(coexist=True)
    fixed = rules[0].fix("  - name: seed_scraping__stations_brands\n  - name: other_seed\n")
    assert "column_types:" in fixed and "station_id:" in fixed


def test_source_database():
    text = "    database: my-project"
    coexist = build_source_database_rule("snowflake", True).fix(text)
    assert coexist == "    database: \"{{ 'my-project' if target.type == 'snowflake' else target.database }}\""
    assert build_source_database_rule("snowflake", False).fix(text) == '    database: "{{ target.database }}"'


def test_incremental_predicates():
    text = "  incremental_predicates: [\"date_diff(a, b, day) > 0\"]"
    assert "none if target.type == 'duckdb'" in build_incremental_predicates_rule(True).fix(text)
    assert build_incremental_predicates_rule(False).fix(text) == "  incremental_predicates: null"


@pytest.mark.parametrize("coexist", [True, False])
def test_external_location_is_inserted(coexist):
    fixed = build_source_external_location_rules(coexist)[0].fix("    error_after: {count: 49, period: hour}\n")
    assert "external_location:" in fixed
    assert ("target.type" in fixed) is coexist


def test_decimal_division():
    text = "select {{ dbt.cast('x', 'decimal') }} / 100.0"
    fixed = build_decimal_division_rule(True).fix(text)
    assert fixed.startswith("select {% if target.type != 'duckdb' %}{{ dbt.cast('x', 'decimal') }} / 100.0{% else %}")
    assert build_decimal_division_rule(True).fix(fixed) == fixed
    once = build_decimal_division_rule(False).fix(text)
    assert once == "select CAST({{ dbt.cast('x', 'decimal') }} / 100.0 AS DECIMAL(18, 6))"
    assert build_decimal_division_rule(False).fix(once) == once


def test_type_float_is_left_alone_where_decimal_drops_the_fraction():
    def fix(targets):
        text = "{{ dbt.type_float() }}"
        for rule in build_jinja_rules("bigquery", targets, True):
            text = rule.fix(text)
        return text

    assert fix(["duckdb"]) == "{{ 'decimal' }}"
    assert fix(["duckdb", "snowflake"]) == "{{ dbt.type_float() }}"


@pytest.mark.parametrize("value", ["x", "sum(x)", "{{ c }}"])
def test_migrated_decimal_division_keeps_its_scale(value):
    from dbt_portable.rules import build_decimal_division_rule

    sql = f"select cast({value} as decimal) / 100.0 as y"
    fixed = f"select CAST(cast({value} as decimal) / 100.0 AS DECIMAL(18, 6)) as y"
    assert build_decimal_division_rule(coexist=False).fix(sql) == fixed
    assert build_decimal_division_rule(coexist=False).fix(fixed) == fixed
    assert build_decimal_division_rule(coexist=True).fix(sql) == sql
