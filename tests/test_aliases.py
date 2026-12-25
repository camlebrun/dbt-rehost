"""ClickHouse reads `n` as the alias in `select n + 1 as n, n * 10 as m`, the others as the column."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from dbt_portable.sql_rewriter import ALIAS_FIRST, Macro, SqlRewriter

HERE = Path(__file__).parents[1] / "conformance"
CASES = yaml.safe_load((HERE / "queries.yml").read_text(encoding="utf-8"))["aliases"]


def tool(source, target, coexist=False):
    macro = Macro(True, "compile-verified")
    return SqlRewriter(source, [target], lambda name: macro, coexist, lambda r: [True] * len(r))


def fixed(sql, source="bigquery"):
    return tool(source, "clickhouse").fix(sql)


@pytest.mark.parametrize(
    ("sql", "written"),
    [
        ("select n + 1 as n, n * 10 as m from t", "select n + 1 as n, t.n * 10 as m from t"),
        ("select n + 1 as n from t as a where n > 3", "select n + 1 as n from t as a where a.n > 3"),
        ("select n + 1 as n, n as m from {{ ref('t') }}", "select n + 1 as n, _source.n as m from {{ ref('t') }} as _source"),
        ("select a as b, b as a from t", "select t.a as b, t.b as a from t"),
        ("select n + 1 as n, n as m from (select 1 as n)", "select n + 1 as n, _source.n as m from (select 1 as n) as _source"),
    ],
)
def test_the_column_is_written_with_its_table(sql, written):
    assert fixed(sql) == written
    assert fixed(written) == written


@pytest.mark.parametrize(
    "sql",
    [
        "select n as n, n * 10 as m from t",
        "select t.n as n, n * 10 as m from t",
        "select n + 1 as p, n * 10 as m from t",
        "select t.n + 1 as n, t.n * 10 as m from t",
        "select n + 1 as n, (select max(n) from u) as m from t",
        "select extract(day from d) as day from t",
    ],
)
def test_the_rest_is_left(sql):
    assert not [m for m in tool("bigquery", "clickhouse").find(sql) if m.kind.startswith("alias")]


def test_a_column_of_a_join_keeps_its_name():
    """In a view, ClickHouse named it `a.id` when the two tables have an `id`: the next model didn't find `id`."""
    joined = "from a inner join b on a.id = b.id"
    assert fixed(f"select a.id, a.x as y, b.z + 1 as z {joined}") == f"select a.id as id, a.x as y, b.z + 1 as z {joined}"
    assert fixed(f"select a.id as id {joined}") == f"select a.id as id {joined}"
    assert fixed("select a.id from a") == "select a.id from a"
    assert tool("bigquery", "postgres").fix(f"select a.id {joined}") == f"select a.id {joined}"


@pytest.mark.parametrize("sql", ["parse_date('%d/%m/%Y', birth)", "parse_timestamp('%Y%m%d', birth)"])
def test_a_date_before_1970_is_read(sql):
    assert "parseDateTime64(" in fixed(f"select {sql} as a from t")


@pytest.mark.parametrize(
    ("join", "reported"),
    [
        ("left join b on a.id = b.id and b.day <= a.day", True),
        ("left outer join b on a.id = b.id and a.day between b.day and b.last where a.id > 1", True),
        ("left join b on a.id = b.id and b.day <= 3", False),
        ("left join b on a.id = b.id where b.day <= a.day", False),
        ("inner join b on a.id = b.id and b.day <= a.day", False),
    ],
)
def test_an_outer_join_on_a_range_is_reported(join, reported):
    found = [m for m in tool("bigquery", "clickhouse").find(f"select a.id as id from a {join}") if "range" in m.kind]
    assert bool(found) is reported and all("manual" in m.support for m in found)


def test_several_tables_are_left_by_hand():
    sql = "select n + 1 as n, n * 10 as m from t join u using (id)"
    (found,) = [m for m in tool("bigquery", "clickhouse").find(sql) if m.kind.startswith("alias")]
    assert "manual" in found.support and fixed(sql) == sql


def test_an_alias_used_again_from_duckdb_is_to_check():
    """`b` is the alias there too, unless the table has a column `b`."""
    sql = "select a + 1 as b, b * 2 as c from t"
    (found,) = [m for m in tool("duckdb", "clickhouse").find(sql) if m.kind.startswith("alias")]
    assert found.evidence["clickhouse"].caveat == ALIAS_FIRST and fixed(sql, "duckdb") == sql


def test_from_clickhouse_it_is_reported():
    (found,) = [m for m in tool("clickhouse", "duckdb").find("select n + 1 as n, n * 10 as m from t") if "alias" in m.kind]
    assert "manual" in found.support


def test_the_other_targets_keep_their_text():
    assert tool("bigquery", "postgres").fix("select n + 1 as n, n * 10 as m from t") == "select n + 1 as n, n * 10 as m from t"


def test_the_stored_queries_are_the_ones_of_today():
    stored = json.loads((HERE / "evidence_aliases.json").read_text(encoding="utf-8"))
    assert set(stored) == {"bigquery", "duckdb", "postgres", "snowflake", "trino"}
    for source, result in stored.items():
        assert set(result["expected"]) == set(CASES) and result["different"] == {}, source


def test_a_sorted_column_keeps_both_rewrites():
    """The table in front of `n` made `nulls first` disappear."""
    sql = "select n + 1 as n, row_number() over (order by n) as r from t"
    assert fixed(sql) == "select n + 1 as n, row_number() over (order by t.n nulls first) as r from t"


@pytest.mark.parametrize(("target", "name"), [("clickhouse", "`n`"), ("postgres", "n"), ("trino", "n")])
def test_a_sorted_name_in_quotes_keeps_both_rewrites(target, name):
    fixed_there = tool("bigquery", target).fix("select row_number() over (order by `n`) as r from t")
    assert f"order by {name} nulls first" in fixed_there


@pytest.mark.parametrize(
    ("sql", "written"),
    [
        ("select date '1967-03-15' as d", "select toDate32('1967-03-15') as d"),
        ("select a from t where d > date '1967-03-15'", "select a from t where d > toDate32('1967-03-15')"),
        ("select timestamp '1967-03-15 10:00:00' as d", "select toDateTime64('1967-03-15 10:00:00', 6, 'UTC') as d"),
        ("select date '2024-03-15' as d", "select date '2024-03-15' as d"),
    ],
)
def test_a_date_written_before_1970(sql, written):
    assert fixed(sql) == written
