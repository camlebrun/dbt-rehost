"""Values that `examples/retail` showed to be wrong on 2026-12-25, with nothing in the report."""

from __future__ import annotations

import pytest

from dbt_portable.evidence import Verdict, function_key
from dbt_portable.sql_detector import generate, parse
from dbt_portable.sql_rewriter import HALFWAY, Macro, SqlRewriter


def tool(target, source="bigquery", step=None):
    options = {"evidence": lambda dialect, key: Verdict(step, "run-verified", portable=False)} if step else {}
    macro = Macro(True, "compile-verified")
    return SqlRewriter(source, [target], lambda name: macro, False, lambda r: [True] * len(r), **options)


@pytest.mark.parametrize(
    ("sql", "target", "written"),
    [
        ("parse_timestamp('%Y-%m-%dT%H:%M:%SZ', s)", "postgres", """'YYYY-MM-DD"T"HH24:MI:SS"Z"'"""),
        ("format_timestamp('%Y-%m-%dT%H', t)", "postgres", """'YYYY-MM-DD"T"HH24'"""),
        ("format_date('Day %Y%m%d', d)", "snowflake", """'"Day" yyyymmDD'"""),
        ("format_date('Day %d', d)", "duckdb", "'Day %d'"),
        ("format_date('%B %Y', d)", "postgres", "'TMMonth YYYY'"),
    ],
)
def test_the_letters_of_a_format_are_not_a_pattern(sql, target, written):
    """`DDTHH24` is the day with its suffix, then `H24`: 05:44 was read as 00:04 on Postgres."""
    text = generate(parse(sql, "bigquery"), target)
    assert written in text
    assert generate(parse(text, target), target) == text


def test_a_format_with_letters_has_its_own_evidence():
    keys = [function_key(parse(f"parse_timestamp('{f}', s)", "bigquery")) for f in ("%Y-%m-%d %H", "%Y-%m-%dT%H")]
    assert keys[1] == f"{keys[0]} text"


@pytest.mark.parametrize(("source", "target"), [("postgres", "duckdb"), ("snowflake", "duckdb"), ("postgres", "snowflake")])
def test_quotes_in_a_format_are_reported(source, target):
    (found,) = tool(target, source).find("select to_char(t, 'YYYY-MM-DD\"T\"HH24:MI') from x")
    assert "manual" in found.support


def test_a_numeric_keeps_its_decimals_on_clickhouse():
    assert "Decimal(28, 6)" in tool("clickhouse", step="native").fix("select cast(price as numeric) from t")


@pytest.mark.parametrize("function", ["unix_seconds(t)", "unix_millis(t)"])
def test_an_epoch_does_not_read_the_session_on_trino(function):
    assert "WITH_TIMEZONE(t, 'UTC')" in tool("trino", step="native").fix(f"select {function} from x")


@pytest.mark.parametrize("target", ["duckdb", "postgres"])
def test_an_epoch_that_reads_the_session_of_trino_is_reported(target):
    (found,) = tool(target, "trino").find("select to_unixtime(t) from x")
    assert "manual" in found.support


def test_a_local_time_does_not_read_the_session_on_duckdb():
    fixed = tool("duckdb").fix("select datetime(t, 'Europe/Paris') from x")
    assert "((t AT TIME ZONE 'UTC') AT TIME ZONE 'Europe/Paris')" in fixed


@pytest.mark.parametrize("target", ["clickhouse", "duckdb", "postgres", "snowflake", "trino"])
@pytest.mark.parametrize("sql", ["round(a * (1 - b / 100), 2)", "round(avg(a), 2)", "round(safe_divide(a, b), 2)"])
def test_a_rounded_division_says_that_its_types_decide(target, sql):
    (found,) = [m for m in tool(target).find(f"select {sql} from x") if m.kind.startswith("ROUND")]
    assert "manual" not in found.support and HALFWAY in found.evidence[target].caveat


def test_a_plain_rounding_says_nothing():
    assert not [m for m in tool("duckdb").find("select round(a, 2) from x") if m.evidence]


def test_the_text_stays_out_of_the_format_on_snowflake():
    fixed = tool("snowflake").fix("select format_date('Day %d', d), parse_datetime('%Y-%m-%dT%H:%M:%S', s) from x")
    assert "CONCAT('Day ', TO_CHAR(" in fixed and """'YYYY-MM-DD"T"HH24:MI:SS'""" in fixed


@pytest.mark.parametrize(
    ("sql", "written"),
    [
        ("date_trunc(d, month)", "makeDate32(toYear(d), toMonth(d), 1)"),
        ("last_day(d)", "addDays(addMonths(makeDate32("),
        ("date(t)", "toDate32(t)"),
        ("format_date('%Y', d)", "Nullable(Date32)"),
        ("cast(x as date)", "Nullable(Date32)"),
        ("cast(x as timestamp)", "Nullable(DateTime64(6, 'UTC'))"),
    ],
)
def test_a_date_before_1970_on_clickhouse(sql, written):
    """`Date` and `DateTime` start in 1970 there: `cast('1967-03-15' as Date)` gave 1970-01-01."""
    from dbt_portable.dialects import dialect_sql

    node = parse(sql, "bigquery")
    assert written in (dialect_sql(node, "clickhouse", False) or generate(node, "clickhouse"))


@pytest.mark.parametrize("types", [{"a": "date"}, {"a": "timestamp"}, {}], ids=["date", "timestamp", "no type"])
def test_the_date_of_a_column_is_written_the_same_for_snowflake_whatever_its_type(types):
    macro = Macro(True, "compile-verified")
    tool = SqlRewriter("bigquery", ["snowflake"], lambda name: macro, False, lambda r: [True] * len(r), types=types)
    assert tool.fix("select date(a) as r from t") == "select DATE(a) as r from t"
    assert not any("manual" in match.support for match in tool.find("select date(a) as r from t"))
