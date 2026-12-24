"""SQL executed on the source for a case becomes the SQL executed on the target for it."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "conformance"))

import run

from dbt_portable import catalog
from dbt_portable.chain import CASE_COLUMNS, chain
from dbt_portable.sql_detector import parse
from dbt_portable.sql_rewriter import Macro, SqlRewriter

TYPES = {"created": "date", "at": "timestamp", "until": "timestamp", "qty": "int64", "price": "numeric"}


def convert(source, target, sql, types=TYPES, coexist=False):
    macro = Macro(True, "compile-verified")
    tool = SqlRewriter(source, [target], lambda name: macro, coexist, lambda r: [True] * len(r), types=types)
    query = f"select {sql} as r from t"
    if any("manual" in m.support for m in tool.find(query)):
        return "manual"
    return tool.fix(query).removeprefix("select ").removesuffix(" as r from t")


def test_the_columns_of_the_cases_are_known():
    assert run.CASES["columns"] == CASE_COLUMNS


@pytest.mark.parametrize(
    ("source", "target", "sql", "expected"),
    [
        ("trino", "postgres", "date_trunc('month', created)", "CAST(DATE_TRUNC('MONTH', created) AS DATE)"),
        ("trino", "duckdb", "date_add('day', 3, created)", "CAST(created + INTERVAL (3) DAY AS DATE)"),
        ("trino", "clickhouse", "date_diff('hour', at, until)", "age('hour', at, until)"),
        ("duckdb", "trino", "repeat(name, 2)", "manual"),  # nothing is proven on the target
        ("clickhouse", "duckdb", "upperUTF8(name)", "upper(name)"),
        ("clickhouse", "postgres", "toBool(qty = 12)", "(qty = 12)"),
        ("clickhouse", "trino", "lengthUTF8(trim(a))", "length(trim(a))"),
    ],
)
def test_the_proven_sql_of_the_target_is_written(source, target, sql, expected):
    got = convert(source, target, sql)
    assert " ".join(got.upper().split()) == " ".join(expected.upper().split())


@pytest.mark.parametrize("types", [{}, {"created": "timestamp"}])
def test_a_type_that_decides_must_be_known(types):
    assert "AS DATE)" not in convert("trino", "postgres", "date_trunc('month', created)", types)


def test_a_literal_that_is_written_differently_is_not_generalised():
    """`'%Y-%m'` is the same text on Trino and ClickHouse, `'%H:%i'` isn't a minute on both."""
    assert chain(parse("date_format(at, '%Y-%i')", "trino"), "trino", "clickhouse", TYPES) is None


def test_an_alias_hides_the_type_of_a_column():
    macro = Macro(True, "compile-verified")
    tool = SqlRewriter("trino", ["postgres"], lambda name: macro, False, lambda r: [True] * len(r), types=TYPES)
    sql = "with a as (select cast(x as timestamp) as created from t) select date_trunc('month', created) from a"
    assert "AS DATE)" not in tool.fix(sql)


def test_types_of_the_catalog(tmp_path):
    def _node(**columns):
        return {"columns": {name: {"name": name, "type": kind} for name, kind in columns.items()}}

    document = {
        "nodes": {"model.p.a": _node(created="DATE", Qty="NUMBER(38,0)", price="NUMBER(28,6)", at="TIMESTAMP_NTZ(9)")},
        "sources": {"source.p.b": _node(created="DATE", at="DATE", tags="ARRAY<STRING>", n="Nullable(Int64)")},
    }
    (tmp_path / "target").mkdir()
    (tmp_path / "target" / "catalog.json").write_text(json.dumps(document))
    types = catalog.column_types(tmp_path, "snowflake")
    assert types["created"] == "date" and types["qty"] == "int64" and types["price"] == "numeric"
    assert "at" not in types and "tags" not in types
    assert catalog.column_types(tmp_path / "nowhere", "snowflake") == {}


@pytest.mark.parametrize(
    ("source", "target", "sql", "expected"),
    [
        ("bigquery", "trino", "row_number() over (order by n)", "row_number() over (order by n nulls first)"),
        ("bigquery", "trino", "rank() over (order by n desc)", "rank() over (order by n desc)"),
        ("bigquery", "postgres", "rank() over (order by n desc, m)", "rank() over (order by n desc nulls last, m nulls first)"),
        ("bigquery", "duckdb", "sum(a) over (order by n nulls last)", "sum(a) over (order by n nulls last)"),
        ("snowflake", "trino", "rank() over (order by n desc)", "rank() over (order by n desc nulls first)"),
        ("trino", "duckdb", "rank() over (order by n)", "rank() over (order by n)"),
    ],
)
def test_the_order_of_nulls_is_kept(source, target, sql, expected):
    assert convert(source, target, sql) == expected


def test_a_query_is_ordered_again_only_with_a_limit():
    macro = Macro(True, "compile-verified")
    tool = SqlRewriter("bigquery", ["trino"], lambda name: macro, False, lambda r: [True] * len(r))
    assert tool.fix("select a from t order by a") == "select a from t order by a"
    assert tool.fix("select a from t order by a limit 3") == "select a from t order by a nulls first limit 3"
    assert tool.fix("select array_agg(a order by b) from t").lower().count("nulls") == 1  # sqlglot's own
    aggregate = "select array_agg(a ignore nulls order by b desc limit 1)[safe_offset(0)] from t"
    assert "nulls last" not in tool.fix(aggregate) and "nulls first" not in tool.fix(aggregate)
    assert "order by a nulls first limit 3)" in tool.fix("select * from (select a from t order by a limit 3)")
