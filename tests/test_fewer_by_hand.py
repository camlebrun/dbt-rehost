"""What `examples/retail` left by hand and that is now written, and a share of a total that was wrong."""

from __future__ import annotations

import pytest

from dbt_portable.dialects import dialect_sql, from_unnest
from dbt_portable.evidence import function_key
from dbt_portable.sql_detector import parse
from dbt_portable.sql_rewriter import Macro, SqlRewriter

TARGETS = ("clickhouse", "duckdb", "postgres", "snowflake", "trino")


def tool(target):
    macro = Macro(True, "compile-verified")
    return SqlRewriter("bigquery", [target], lambda name: macro, False, lambda r: [True] * len(r))


def written(sql, target):
    return dialect_sql(parse(sql, "bigquery"), target, False)


@pytest.mark.parametrize("target", ["postgres", "trino"])
@pytest.mark.parametrize("window", ["()", "(partition by g)", "(order by g rows unbounded preceding)"])
def test_a_share_of_a_total_is_not_an_integer_division(target, window):
    """`n / sum(n) over ()` gave 0 between two integers, with nothing in the report."""
    fixed = tool(target).fix(f"select n / sum(n) over {window} as share from t")
    assert "CAST(n AS DOUBLE" in fixed and "/ sum(n) over (" in fixed


def test_a_rounded_share_is_read():
    (found, *_) = [m for m in tool("postgres").find("select round(100 * n / sum(n) over (), 2) from t") if "ROUND" in m.kind]
    assert "manual" not in found.support


@pytest.mark.parametrize("unit", ["year", "quarter", "month"])
def test_a_number_of_periods_is_an_integer_on_postgres(unit):
    """`date_part` gives a double, which a contract on an integer refuses."""
    assert written(f"date_diff(a, b, {unit})", "postgres").endswith("AS BIGINT)")


@pytest.mark.parametrize("target", TARGETS)
def test_a_calendar_is_written(target):
    fixed = tool(target).fix("select day from unnest(generate_date_array(date '2024-01-01', date '2024-01-31')) as day")
    assert "generate_date_array" not in fixed.lower()


def test_a_calendar_by_month_is_left_by_hand():
    """After January 31 and February 29, the engines don't agree on March."""
    array = "unnest(generate_date_array(date '2024-01-31', date '2024-12-31', interval 1 month))"
    assert all(from_unnest(parse(array, "bigquery"), "m", target) is None for target in TARGETS)
    assert function_key(parse(array, "bigquery")) == "Unnest dates MONTH"


@pytest.mark.parametrize("target", ["clickhouse", "snowflake"])
def test_a_calendar_that_reads_a_column_is_left_by_hand(target):
    assert from_unnest(parse("unnest(generate_date_array(t.a, t.b))", "bigquery"), "day", target) is None


@pytest.mark.parametrize("target", TARGETS)
def test_a_format_gives_null_for_a_null(target):
    """CONCAT leaves a NULL out on Postgres and DuckDB, `||` doesn't."""
    assert " || " in written("format('%d-%s', a, b)", target)


@pytest.mark.parametrize("arguments", ["'%05d', a", "'%t', a", "'%d%%', a", "a, b", "'%d', a, b"])
def test_another_format_is_left_by_hand(arguments):
    assert written(f"format({arguments})", "postgres") is None


@pytest.mark.parametrize("function", ["lag", "lead"])
def test_no_row_gives_null_on_clickhouse(function):
    """A column that isn't Nullable gave 0."""
    assert written(f"{function}(n, 2)", "clickhouse") == f"{function}(toNullable(n), 2)"


@pytest.mark.parametrize("target", TARGETS)
def test_the_last_item_of_a_text(target):
    fixed = tool(target).fix("select array_reverse(split(path, ' > '))[offset(0)] as leaf from t")
    assert "[offset(" not in fixed and "CASE WHEN" not in fixed


@pytest.mark.parametrize("target", ["duckdb", "postgres", "trino"])
def test_the_first_row_keeps_every_key_of_the_order(target):
    sql = written("array_agg(a order by b desc, c limit 1)[offset(0)]", target)
    assert "ORDER BY b DESC NULLS LAST, c NULLS FIRST" in sql and "LIMIT" not in sql


@pytest.mark.parametrize("target", ["duckdb", "postgres"])
def test_lag_from_clickhouse_is_to_check(target):
    macro = Macro(True, "compile-verified")
    sut = SqlRewriter("clickhouse", [target], lambda name: macro, False, lambda r: [True] * len(r))
    (found,) = sut.find("select lag(n) over (order by id) from t")
    assert "manual" not in found.support and "isn't Nullable" in found.evidence[target].caveat


@pytest.mark.parametrize("source", ["duckdb", "postgres", "trino"])
def test_an_array_with_nulls_is_reported_for_snowflake(source):
    """ARRAY_AGG leaves NULLs out there: the first item was another one."""
    macro = Macro(True, "compile-verified")
    sut = SqlRewriter(source, ["snowflake"], lambda name: macro, False, lambda r: [True] * len(r))
    assert any("manual" in m.support for m in sut.find("select array_agg(s order by id) from t"))
