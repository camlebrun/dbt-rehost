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


@pytest.mark.parametrize(
    ("target", "sql", "expected"),
    [
        ("trino", "created + interval 3 day", "date_add('day', 3, created)"),  # a number, not '3'
        ("duckdb", "avgIf(qty, price > 2)", "avg(case when (price > 2) then qty end)"),
        ("postgres", "splitByChar(';', assumeNotNull(name))[2]", "split_part(coalesce(name, ''), ';', 2)"),
        ("duckdb", "isNull(qty)", "CAST(qty IS NULL AS INTEGER)"),
        ("snowflake", "match(name, '[0-9]+')", "CAST(REGEXP_INSTR(name, '[0-9]+') > 0 AS INTEGER)"),
        ("snowflake", "length(name)", "length(to_binary(name, 'UTF-8'))"),
        ("trino", "JSONExtractString(doc, 'k')", "manual"),  # 1.50 or 1.5
        ("duckdb", "left(name, 3)", "manual"),  # half a character
        ("duckdb", "quantileExact(0.5)(price)", "manual"),  # executed on whole numbers only
        ("duckdb", "quantileExact(0.5)(unknown)", "manual"),
    ],
)
def test_what_people_write_on_clickhouse(target, sql, expected):
    got = convert("clickhouse", target, sql)
    assert " ".join(got.upper().split()) == " ".join(expected.upper().split())


def test_a_text_given_once_can_be_written_twice():
    written = convert("clickhouse", "duckdb", "position(name, 'xy')")
    assert written.count("'xy'") == 2 and "'o'" not in written


@pytest.mark.parametrize("sql", ["quantileExact(0.9)(qty)", "round(quantileExact(0.9)(qty), 1)"])
def test_the_parameters_and_the_arguments_are_one_call(sql):
    written = convert("clickhouse", "duckdb", sql)
    assert "0.9" in written and "quantile" not in written.lower() and written.count("(") == written.count(")")


def test_a_test_of_clickhouse_stays_a_condition_in_a_where():
    macro = Macro(True, "compile-verified")
    tool = SqlRewriter("clickhouse", ["snowflake"], lambda name: macro, False, lambda r: [True] * len(r), types=TYPES)
    assert "CAST" not in tool.fix("select a from t where isNull(qty)")
    assert tool.fix("select a from t where match(name, 'x')").endswith("where (REGEXP_INSTR(name, 'x') > 0)")


@pytest.mark.parametrize(
    ("target", "sql", "expected"),
    [
        ("duckdb", "qty / nullif(other, 0)", "(qty // nullif(other, 0))"),
        ("snowflake", "created - interval '7 days'", "cast(dateadd(day, -7, created) as timestamp)"),
        ("trino", "name ilike 'h%'", "(LOWER(name) LIKE LOWER('h%'))"),
        ("clickhouse", "name ilike 'h%'", "toBool(name ILIKE 'h%')"),
        ("trino", "name ~ '[a-z]+'", "REGEXP_LIKE(name, '[a-z]+')"),
        ("clickhouse", "initcap(name)", "initcapUTF8(name)"),
        ("trino", "doc::json ->> 'k'", "manual"),  # the spaces of an object
        ("duckdb", "qty::numeric / 2", "manual"),
    ],
)
def test_what_people_write_on_postgres(target, sql, expected):
    got = convert("postgres", target, sql, TYPES | {"other": "int64"})
    assert " ".join(got.upper().split()) == " ".join(expected.upper().split())


@pytest.mark.parametrize("target", ["duckdb", "trino", "snowflake", "clickhouse"])
def test_the_last_row_may_be_one_without_a_key(target):
    """Postgres puts NULLs first with `desc`: `max_by` leaves them out."""
    written = convert("postgres", target, "(array_agg(name order by qty desc))[1]")
    assert "NULL" in written.upper()


@pytest.mark.parametrize(
    ("source", "target", "sql", "expected"),
    [
        # The case itself, with known types: a vaguer one that also matches doesn't matter.
        ("snowflake", "clickhouse", "CAST(SPLIT(name, ',')[0] AS VARCHAR)", "arrayElementOrNull"),
        ("duckdb", "trino", "((at AT TIME ZONE 'UTC') AT TIME ZONE 'Europe/Paris')", "WITH_TIMEZONE"),
        # `JSON_EXTRACT` doesn't give what BigQuery does for a JSON null: nothing is proven through it.
        ("duckdb", "trino", "(name -> '$.a')", "manual"),
        ("duckdb", "trino", "(name -> '$.a[0]')", "manual"),
        ("trino", "snowflake", "json_extract_scalar(name, '$.Other')", "JSON_EXTRACT_PATH_TEXT(name, 'Other')"),
        ("trino", "postgres", "json_extract_scalar(name, '$.my-key')", "manual"),
        ("duckdb", "snowflake", "name ->> '$.other'", "other"),
        ("duckdb", "trino", "name ->> '$.other'", "manual"),  # NULL for an object
        ("snowflake", "trino", "parse_json(name):other::varchar", "manual"),
    ],
)
def test_the_case_that_says_the_most_decides(source, target, sql, expected):
    assert expected in convert(source, target, sql, TYPES | {"name": "string"})


@pytest.mark.parametrize(
    ("target", "sql", "expected"),
    [
        ("duckdb", "from_iso8601_timestamp(name)", "DATE_TRUNC('MILLISECONDS', CAST(name AS TIMESTAMPTZ))"),
        ("postgres", "from_iso8601_timestamp(name)", "DATE_TRUNC('MILLISECONDS', CAST(name AS TIMESTAMPTZ))"),
        ("clickhouse", "from_iso8601_timestamp(name)", "manual"),  # no time zone in the type
        ("snowflake", "from_iso8601_timestamp(name)", "manual"),
        ("duckdb", "from_iso8601_timestamp_nanos(name)", "manual"),  # no nanoseconds there
    ],
)
def test_an_iso_timestamp_of_trino_stops_at_the_millisecond(target, sql, expected):
    assert convert("trino", target, sql) == expected


@pytest.mark.parametrize("sql", ["substr(name, 2)", "substring(name, 2)", "leftPad(name, 5, '*')", "reverse(name)"])
def test_what_counts_bytes_on_clickhouse_is_reported(sql):
    assert convert("clickhouse", "duckdb", sql) == "manual"
    assert convert("duckdb", "clickhouse", "substr(name, 3)") == "substringUTF8(name, 3)"


@pytest.mark.parametrize(
    ("source", "target", "sql", "manual"),
    [
        ("trino", "postgres", "(day_of_year(d) + 6) / 7", True),
        ("postgres", "trino", "extract(doy from d) / 7", True),
        ("trino", "postgres", "cast(day_of_year(d) as bigint) / 7", False),
        ("trino", "postgres", "n / 7", False),
    ],
)
def test_a_part_of_a_date_is_an_integer_on_trino_only(source, target, sql, manual):
    """15 / 7 is 2 on Trino. On Postgres `extract` gives a NUMERIC, and 2.14."""
    macro = Macro(True, "compile-verified")
    found = SqlRewriter(source, [target], lambda name: macro, False, lambda r: [True] * len(r)).find(f"select {sql} as r from t")
    assert any(m.kind == "a / b" and "manual" in m.support for m in found) is manual


@pytest.mark.parametrize("source", ["duckdb", "postgres"])
@pytest.mark.parametrize(
    ("target", "sql", "expected"),
    [
        ("clickhouse", "regexp_replace(a, 'x', 'y', 'g')", "replaceRegexpAll(a, 'x', 'y')"),
        ("clickhouse", "regexp_replace(a, 'x', 'y')", "replaceRegexpOne(a, 'x', 'y')"),
        ("snowflake", "regexp_replace(a, 'x', 'y', 'g')", "REGEXP_REPLACE(a, 'x', 'y')"),
        ("snowflake", "regexp_replace(a, 'x', 'y')", "manual"),
        ("trino", "regexp_replace(a, 'x', 'y', 'g')", "REGEXP_REPLACE(a, 'x', 'y')"),
        ("trino", "regexp_replace(a, 'x', 'y')", "manual"),
        ("trino", "regexp_replace(a, '(x)', '\\1', 'g')", "manual"),
        ("clickhouse", "regexp_replace(a, 'x', 'y', 'gi')", "manual"),
        ("clickhouse", "regexp_replace(a, 'x', b, 'g')", "manual"),
    ],
)
def test_the_first_match_or_all_of_them(source, target, sql, expected):
    """`regexp_replace('hello', 'l', 'L')` is heLlo on DuckDB and Postgres, heLLo on the others."""
    assert convert(source, target, sql) == expected


def test_a_zero_is_not_any_number():
    """`substr(a, 0)` is the whole text on DuckDB, but `substr(a, 0, 2)` has one character: BigQuery
    gives two."""
    assert convert("duckdb", "clickhouse", "substr(name, 0)") == "substringUTF8(name, 1)"
    assert convert("duckdb", "clickhouse", "substr(name, 0, 2)") == "manual"
    assert convert("bigquery", "clickhouse", "substr(name, 0, 2)") == "substringUTF8(name, 1, 2)"


@pytest.mark.parametrize("source", ["bigquery", "duckdb", "postgres", "snowflake", "trino"])
def test_today_needs_parentheses_on_clickhouse(source):
    assert convert(source, "clickhouse", "current_date") == "current_date()"
    assert convert(source, "clickhouse", "created < current_date") == "toBool(created < current_date())"
    assert convert(source, "postgres", "current_date") == "current_date"


def test_today_is_a_date():
    sql = "date_trunc('month', current_date)"
    assert "current_date()" in convert("trino", "clickhouse", sql) and convert("trino", "clickhouse", sql) != "manual"
    assert convert("trino", "postgres", sql).upper() == "CAST(DATE_TRUNC('MONTH', CURRENT_DATE) AS DATE)"
    assert convert("duckdb", "clickhouse", "current_date()") == "current_date()"


def test_coexist_writes_today_for_clickhouse_only():
    macro = Macro(True, "compile-verified")
    both = SqlRewriter("duckdb", ["clickhouse", "postgres"], lambda name: macro, True, lambda r: [True] * len(r))
    fixed = both.fix("select a from t where a < current_date")
    assert "'clickhouse'" in fixed or "{% else %}current_date(){% endif %}" in fixed
    assert both.fix(fixed) == fixed


@pytest.mark.parametrize("source", ["postgres", "duckdb", "trino", "snowflake", "clickhouse"])
@pytest.mark.parametrize("target", ["postgres", "duckdb", "trino", "snowflake", "clickhouse"])
def test_an_exact_count_is_never_written_as_an_approximate_one(source, target):
    """Postgres has no approximate count: BigQuery's is written exactly there, which can't be read backwards."""
    link = chain(parse("count(distinct m)", source), source, target, TYPES)
    written = "" if link is None else link.sql.lower()
    assert not any(name in written for name in ("approx", "uniq(", "uniqcombined", "uniqhll"))


@pytest.mark.parametrize(
    ("source", "sql", "expected"),
    [
        ("duckdb", "row_number() over (order by n)", "row_number() over (order by n is null, n)"),
        ("duckdb", "row_number() over (order by n desc)", "row_number() over (order by n desc)"),  # last on both
        ("postgres", "row_number() over (order by n desc)", "row_number() over (order by n is null desc, n desc)"),
        ("trino", "sum(n) over (order by n asc)", "sum(n) over (order by n is null, n asc)"),
    ],
)
def test_nulls_stay_at_the_same_end_on_bigquery(source, sql, expected):
    """BigQuery refuses NULLS LAST in a window that sums: a key before the other one is read everywhere."""
    macro = Macro(True, "compile-verified")
    tool = SqlRewriter(source, ["bigquery"], lambda name: macro, False, lambda r: [True] * len(r), only_executed=False)
    assert tool.fix(f"select {sql} as r from t") == f"select {expected} as r from t"


@pytest.mark.parametrize(
    ("source", "sql"),
    [("trino", "date_add('day', 7, d)"), ("clickhouse", "d + interval 1 day"), ("duckdb", "d - d2"), ("postgres", "d - d2")],
)
def test_to_bigquery_an_unknown_type_is_left_to_a_human(source, sql):
    """BigQuery has one function for a DATE and another for a TIMESTAMP, and `d - d2` is an interval there."""
    assert convert(source, "bigquery", sql, types={}) == "manual"


@pytest.mark.parametrize(("column", "written"), [("d", "date(d)"), ("t", "extract(date from t)")])
def test_the_case_with_the_type_of_the_column_comes_first(column, written):
    """`extract(date from d)` of a date is refused by BigQuery: the case ran on a timestamp."""
    node = parse(f"toDate32({column})", "clickhouse")

    assert chain(node, "clickhouse", "bigquery", {"d": "date", "t": "timestamp"}).sql == written


@pytest.mark.parametrize("target", ["duckdb", "snowflake"])
def test_two_types_written_alike_need_no_type(target):
    """`toDate32(x)`: the cases on a date and on a timestamp write the same here, so either is right."""
    link = chain(parse("toDate32(x)", "clickhouse"), "clickhouse", target, {})

    assert link is not None and link.sql.lower() == "date(x)"


def test_a_case_that_says_less_does_not_hide_the_one_that_says_more():
    """`toDate32(…)` around a parsed text is that parsing, not a date of an unknown type."""
    node = parse("toDate32(parseDateTime64(ymd, '%Y%m%d', 'UTC'))", "clickhouse")

    assert chain(node, "clickhouse", "snowflake", {}).sql == "DATE(ymd, 'yyyymmDD')"
