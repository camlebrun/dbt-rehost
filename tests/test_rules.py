from __future__ import annotations

from dbt_portable.rules import (
    BACKTICK_IDENTIFIER_RULE,
    BARE_CURRENT_DATE_RULE,
    CONCAT_RULE,
    DATEADD_RULE,
    DATEDIFF_RULE,
    DECIMAL_PRECISION_RULE,
    INCREMENTAL_PREDICATES_RULE,
    MANUAL_FUNCTION_RULE,
    SOURCE_DATABASE_RULE,
    build_cast_rule,
    build_contract_data_type_rule,
    build_seed_column_type_rule,
    build_seed_missing_column_types_rules,
    build_source_external_location_rules,
    build_sql_rules,
)


def test_backtick_identifier_rule():
    text = "select `type` from t"
    assert BACKTICK_IDENTIFIER_RULE.fix(text) == "select {{ adapter.quote('type') }} from t"


def test_cast_rule_string():
    rule = build_cast_rule()
    text = "select cast(x as string) as y"
    fixed = rule.fix(text)
    assert "dbt.safe_cast('x', api.Column.translate_type('string'))" in fixed


def test_cast_rule_safe_cast_prefix_collapses():
    rule = build_cast_rule()
    text = "select safe_cast(x as int64) as y"
    fixed = rule.fix(text)
    assert "safe_dbt" not in fixed
    assert "dbt.safe_cast('x', dbt.type_bigint())" in fixed


def test_cast_rule_matches_uppercase_sql():
    rule = build_cast_rule()
    text = "SELECT CAST(x AS STRING) AS y FROM t"
    fixed = rule.fix(text)
    assert "dbt.safe_cast('x', api.Column.translate_type('string'))" in fixed


def test_decimal_precision_rule_matches_uppercase_sql():
    text = "SELECT CAST(x AS NUMERIC(10,2)) AS y FROM t"
    fixed = DECIMAL_PRECISION_RULE.fix(text)
    assert "CAST(x AS DECIMAL(10, 2))" in fixed


def test_datediff_rule_matches_uppercase_sql():
    text = "SELECT DATE_DIFF(a, b, DAY) AS d FROM t"
    fixed = DATEDIFF_RULE.fix(text)
    assert "dbt.datediff('b', 'a', 'DAY')" in fixed


def test_decimal_precision_rule():
    text = "select cast(x as numeric(10,2)) as y"
    fixed = DECIMAL_PRECISION_RULE.fix(text)
    assert "cast(x as DECIMAL(10, 2))" in fixed


def test_datediff_rule_swaps_args():
    text = "select date_diff(a, b, day) as d"
    fixed = DATEDIFF_RULE.fix(text)
    assert "dbt.datediff('b', 'a', 'day')" in fixed


def test_dateadd_rule_negates_for_sub():
    text = "select date_sub(x, INTERVAL 3 day) as d"
    fixed = DATEADD_RULE.fix(text)
    assert "dbt.dateadd('day', -3, 'x')" in fixed


def test_dateadd_rule_positive_for_add():
    text = "select date_add(x, INTERVAL 3 day) as d"
    fixed = DATEADD_RULE.fix(text)
    assert "dbt.dateadd('day', 3, 'x')" in fixed


def test_manual_function_rule_is_not_fixable():
    text = "select MD5(x) as h"
    matches = MANUAL_FUNCTION_RULE.find(text)
    assert len(matches) == 1
    assert MANUAL_FUNCTION_RULE.fixable is False
    assert MANUAL_FUNCTION_RULE.fix(text) == text


def test_bare_current_date_rule():
    text = "select CURRENT_DATE() as d"
    fixed = BARE_CURRENT_DATE_RULE.fix(text)
    assert "dbt.cast(dbt.current_timestamp(), api.Column.translate_type('date'))" in fixed


def test_concat_rule_via_module_instance():
    text = "select CONCAT(a, b) as c"
    fixed = CONCAT_RULE.fix(text)
    assert 'dbt.concat(["a", "b"])' in fixed


def test_build_contract_data_type_rule_hybrid_ternary():
    bq_types = {"int64": "int64"}
    target_types = {"int64": "bigint"}
    rule = build_contract_data_type_rule(bq_types, target_types, "duckdb", hybrid=True)
    text = "      data_type: int64"
    fixed = rule.fix(text)
    assert "'bigint' if target.type == 'duckdb' else 'int64'" in fixed


def test_build_contract_data_type_rule_non_hybrid_cutover():
    bq_types = {"int64": "int64"}
    target_types = {"int64": "bigint"}
    rule = build_contract_data_type_rule(bq_types, target_types, "duckdb", hybrid=False)
    text = "      data_type: int64"
    fixed = rule.fix(text)
    assert fixed == "      data_type: \"{{ 'bigint' }}\""


def test_build_seed_column_type_rule_skips_identical_literals():
    bq_types = {"date": "date"}
    target_types = {"date": "date"}
    rule = build_seed_column_type_rule(bq_types, target_types, "duckdb", hybrid=True)
    text = "      my_col: date"
    assert rule.find(text) == []


def test_build_seed_column_type_rule_ternary():
    bq_types = {"int64": "int64"}
    target_types = {"int64": "bigint"}
    rule = build_seed_column_type_rule(bq_types, target_types, "duckdb", hybrid=True)
    text = "      station_id: int64"
    fixed = rule.fix(text)
    assert "'bigint' if target.type == 'duckdb' else 'int64'" in fixed


def test_build_seed_missing_column_types_rules_inserts_config():
    rules = build_seed_missing_column_types_rules({}, {"duckdb": "bigint"}, "duckdb", hybrid=True)
    assert len(rules) == 2
    text = "  - name: seed_scraping__stations_brands\n  - name: other_seed\n"
    fixed = rules[0].fix(text)
    assert "config:" in fixed
    assert "column_types:" in fixed
    assert "station_id:" in fixed


def test_source_database_rule():
    text = "    database: my-bq-project"
    fixed = SOURCE_DATABASE_RULE.fix(text)
    assert "\"{{ 'my-bq-project' if target.type == 'bigquery' else target.database }}\"" in fixed


def test_incremental_predicates_rule():
    text = "  incremental_predicates: [\"date_diff(a, b, day) > 0\"]"
    fixed = INCREMENTAL_PREDICATES_RULE.fix(text)
    assert "none if target.type == 'duckdb'" in fixed


def test_build_source_external_location_rules_inserts_meta_block():
    rules = build_source_external_location_rules()
    assert len(rules) == 2
    text = "    error_after: {count: 49, period: hour}\n"
    fixed = rules[0].fix(text)
    assert "external_location:" in fixed


def test_build_sql_rules_returns_nonempty_list():
    rules = build_sql_rules()
    assert len(rules) > 5
