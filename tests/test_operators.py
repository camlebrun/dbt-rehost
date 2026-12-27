"""Operators of Postgres that a target doesn't run alike, measured on 2026-12-27: each is in the report."""

from __future__ import annotations

import pytest

from dbt_portable.sql_rewriter import Macro, SqlRewriter


def reported(target, sql, source="postgres"):
    macro = Macro(True, "compile-verified")
    tool = SqlRewriter(source, [target], lambda name: macro, False, lambda r: [True] * len(r))
    return any("manual" in match.support for match in tool.find(sql))


SILENT = {
    "a #>> '{x}'": ["duckdb", "snowflake", "trino", "clickhouse"],
    "a #> '{x}'": ["duckdb", "snowflake", "trino", "clickhouse"],
    "a @> b": ["snowflake", "trino", "clickhouse"],
    "a <@ b": ["snowflake", "trino", "clickhouse"],
    "a && b": ["snowflake", "trino", "clickhouse"],
    "a ~* 'x'": ["trino", "clickhouse"],
    "a !~ 'x'": ["snowflake", "trino", "clickhouse"],
    "a !~* 'x'": ["trino", "clickhouse"],
    "a ~~ 'x'": ["trino"],
    "a !~~ 'x'": ["snowflake", "trino", "clickhouse"],
    "a << 1": ["trino", "clickhouse"],
    "a >> 1": ["trino", "clickhouse"],
    "a & 3": ["trino", "clickhouse"],
    "a | 3": ["trino", "clickhouse"],
    "a # 3": ["duckdb", "snowflake", "trino", "clickhouse"],
}


@pytest.mark.parametrize(("operator", "target"), [(o, t) for o, targets in SILENT.items() for t in targets])
def test_an_operator_the_target_does_not_run_alike_is_reported(operator, target):
    assert reported(target, f"select {operator} as r from t")


@pytest.mark.parametrize(("operator", "target"), [(o, t) for o, targets in SILENT.items() for t in targets])
def test_inside_a_call_it_is_reported_or_written_another_way(operator, target):
    """`coalesce(a # 3, 0)` is `BITWISE_XOR(a, 3)` on Trino: nothing left to say there."""
    query = f"select coalesce({operator}, 'u') as r from t"
    if reported(target, query):
        return
    macro = Macro(True, "compile-verified")
    written = SqlRewriter("postgres", [target], lambda name: macro, False, lambda r: [True] * len(r)).fix(query)
    token = operator.split()[1]
    assert token.lstrip("!") not in written and not (token == "#" and "^" in written), written


def test_an_exclusive_or_written_with_a_caret_is_reported_for_clickhouse():
    assert reported("clickhouse", "select coalesce(a # 3, 0) as r from t")


@pytest.mark.parametrize(
    ("target", "sql"),
    [
        ("duckdb", "select a @> b as r from t"),
        ("duckdb", "select a from t where a ~* 'x'"),
        ("trino", "select '#>>' as r, a || b as s, a <> b as d from t"),
        ("trino", "select a < b as r, a > b as s from t"),
    ],
)
def test_what_runs_alike_is_left_alone(target, sql):
    assert not reported(target, sql)
