"""Between two dialects that were measured, a function that was never executed is reported."""

from __future__ import annotations

import pytest

from dbt_portable.sql_rewriter import Macro, SqlRewriter


def tool(source, *targets, coexist=False):
    macro = Macro(True, "compile-verified")
    return SqlRewriter(source, targets, lambda name: macro, coexist, lambda r: [True] * len(r))


@pytest.mark.parametrize(
    ("source", "target", "sql"),
    [
        ("trino", "duckdb", "bitwise_xor_agg(a)"),
        ("snowflake", "duckdb", "soundex(a)"),
        ("duckdb", "postgres", "atan2(a, b)"),
        ("postgres", "snowflake", "covar_pop(a, b)"),
    ],
)
def test_a_function_never_executed_is_reported_and_not_written(source, target, sql):
    rewriter = tool(source, target)
    query = f"select {sql} as r from t"
    found = rewriter.find(query)
    assert found and all("manual" in match.support for match in found)
    assert rewriter.fix(query) == query


def test_the_report_says_why():
    (found,) = tool("duckdb", "postgres").find("select atan2(a, b) as r from t")
    assert "never executed from duckdb to postgres" in found.macro


@pytest.mark.parametrize(
    "sql", ["sum(a)", "coalesce(a, 0)", "upper(a)", "power(a, 2)", "count(distinct a)", "lead(a) over (order by b nulls last)"]
)
def test_what_was_executed_is_not_reported(sql):
    assert tool("duckdb", "snowflake").find(f"select {sql} as r from t") == []


def test_a_direction_never_measured_is_left_as_it_was():
    """To BigQuery nothing was executed: reporting everything would say nothing."""
    assert tool("duckdb", "bigquery").find("select atan2(a, b) as r from t") == []


@pytest.mark.parametrize("sql", ["cast(a as {{ dbt.type_string() }})", "a::{{ dbt.type_int() }}", "cast(a as {{ my_type }})"])
def test_a_type_that_jinja_gives_is_not_a_function(sql):
    """dbt writes the right one for each dialect."""
    assert not any("never executed" in m.macro for m in tool("duckdb", "postgres").find(f"select {sql} as r from t"))
