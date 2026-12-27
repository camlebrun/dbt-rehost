"""Decimals lost without any rounding, measured on 2026-12-27: `2.00 / 3` is 0.66 on ClickHouse, and the average of
`decimal(18, 2)` is rounded to 2 decimals on Trino."""

from __future__ import annotations

import pytest

from dbt_portable.sql_rewriter import AVERAGE_ON_TRINO, TRUNCATED, Macro, SqlRewriter

TYPES = {"price": "numeric", "ratio": "float64", "qty": "int64"}


def said(source, target, sql, notice, types=TYPES):
    macro = Macro(True, "compile-verified")
    tool = SqlRewriter(source, [target], lambda name: macro, False, lambda r: [True] * len(r), types=types)
    return any(notice in v.caveat for m in tool.find(f"select {sql} as r from t") for v in m.evidence.values())


@pytest.mark.parametrize(
    ("source", "target"),
    [("postgres", "clickhouse"), ("bigquery", "clickhouse"), ("clickhouse", "postgres"), ("clickhouse", "duckdb")],
)
@pytest.mark.parametrize("sql", ["price / 3", "sum(price / qty)"])
def test_a_truncated_division_is_said_from_and_to_clickhouse(source, target, sql):
    assert said(source, target, sql, TRUNCATED)


@pytest.mark.parametrize("source", ["postgres", "duckdb", "bigquery"])
def test_an_average_of_decimals_is_said_from_and_to_trino(source):
    assert said(source, "trino", "avg(price)", AVERAGE_ON_TRINO)
    assert said("trino", source, "avg(price)", AVERAGE_ON_TRINO)


@pytest.mark.parametrize("sql", ["ratio / 3", "qty / qty"])
def test_floats_and_integers_are_not_truncated_decimals(sql):
    assert not said("postgres", "clickhouse", sql, TRUNCATED)


def test_nothing_between_others():
    assert not said("postgres", "duckdb", "price / 3", TRUNCATED)
    assert not said("postgres", "duckdb", "avg(price)", AVERAGE_ON_TRINO)
    assert not said("postgres", "trino", "avg(ratio)", AVERAGE_ON_TRINO)
