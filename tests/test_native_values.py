"""Runs the DuckDB version of BigQuery functions. The expected values come from BigQuery's
documentation of each function."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from dbt_portable.sql_rewriter import Macro, SqlRewriter

duckdb = pytest.importorskip("duckdb")
D = "date '2024-02-29'"


def migrate(sql, target="duckdb"):
    rewriter = SqlRewriter(
        "bigquery", [target], lambda name: Macro(True, "compile-verified"), False, lambda rewrites: [True] * len(rewrites)
    )
    return rewriter.fix(sql)


def value(expression, rows=None):
    source = f" from (values {rows}) as t(v, w)" if rows else ""
    return duckdb.sql(migrate(f"select {expression}{source}")).fetchall()[0][0]


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        (f"date_trunc({D}, month)", date(2024, 2, 1)),
        (f"date_trunc({D}, year)", date(2024, 1, 1)),
        # 2024-02-29 is a Thursday.
        (f"date_trunc({D}, week)", date(2024, 2, 25)),
        (f"date_trunc({D}, week(monday))", date(2024, 2, 26)),
        (f"date_trunc({D}, isoweek)", date(2024, 2, 26)),
        ("date_trunc(date '2024-02-25', week)", date(2024, 2, 25)),
        ("date_trunc(date '2024-02-25', isoweek)", date(2024, 2, 19)),
        ("timestamp_trunc(timestamp '2024-02-29 10:59:30', hour)", datetime(2024, 2, 29, 10)),
        ("timestamp_diff(timestamp '2024-01-01 11:01:00', timestamp '2024-01-01 10:59:00', hour)", 0),
        ("timestamp_diff(timestamp '2024-01-01 10:59:00', timestamp '2024-01-01 12:00:00', hour)", -1),
        ("timestamp_add(timestamp '2024-01-01 23:30:00', interval 1 hour)", datetime(2024, 1, 2, 0, 30)),
        ("json_value('{\"b\": 1}', '$.b')", "1"),
        ("json_value('{\"b\": {\"c\": 1}}', '$.b')", None),
        ("json_value('{\"b\": 1}', '$.z')", None),
        ("regexp_extract('axb', r'x(.)')", "b"),
        ("regexp_extract('abc', r'x(.)')", None),
        ("regexp_contains('abc', r'b')", True),
        ("to_hex(md5('a'))", "0cc175b9c0f1b6a831c399e269772661"),
        ("strpos('abc', 'c')", 3),
        ("last_day(date '2024-02-03', month)", date(2024, 2, 29)),
        ("length('été')", 3),
    ],
)
def test_same_value_as_bigquery(expression, expected):
    result = value(expression)
    if isinstance(result, datetime):
        result = result.replace(tzinfo=None)  # the session's zone, the one the literal was read in
    assert result == expected and type(result) is type(expected)


@pytest.mark.parametrize(
    ("expression", "rows", "expected"),
    [
        ("string_agg(v, '-' order by w desc)", "('a', 1), ('b', 2), (null, 3)", "b-a"),
        ("string_agg(v)", "('a', 1), ('b', 2)", "a,b"),
        ("string_agg(v, '-')", "(nullif('a', 'a'), 1)", None),
        ("date_add(v, interval w day)", "(date '2024-02-28', 2)", date(2024, 3, 1)),
        ("date_sub(v, interval w month)", "(date '2024-03-31', 1)", date(2024, 2, 29)),
        ("logical_or(v)", "(false, 1), (true, 2)", True),
        ("countif(v)", "(true, 1), (null, 2), (false, 3)", 1),
    ],
)
def test_same_value_over_rows(expression, rows, expected):
    result = value(expression, rows)
    assert result == expected and type(result) is type(expected)


def test_countif_fits_a_bigint_contract():
    assert duckdb.sql(migrate("select typeof(countif(true))")).fetchall() == [("BIGINT",)]


def on_snowflake(expression):
    rewriter = SqlRewriter(
        "bigquery", ["snowflake"], lambda name: Macro(True, "compile-verified"), False, lambda rewrites: [True] * len(rewrites)
    )
    query = f"select {expression} from t"
    return query, rewriter.fix(query), rewriter.find(query)


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("date_trunc(d, month)", "DATE_TRUNC('MONTH', d)"),
        ("timestamp_trunc(t, hour)", "DATE_TRUNC('HOUR', t)"),
        ("logical_or(a)", "BOOLOR_AGG(a)"),
        ("`status`", "status"),
    ],
)
def test_written_on_snowflake(sql, expected):
    assert on_snowflake(sql)[1] == f"select {expected} from t"


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("string_agg(a)", "IFF(COUNT(a) > 0, LISTAGG(a, ','), NULL)"),
        ("date_trunc(d, isoweek)", "DATEADD(DAY, 1 - DAYOFWEEKISO(d), d)"),
        ("date_trunc(d, week)", "DATEADD(DAY, -MOD(DAYOFWEEKISO(d), 7), d)"),
        ("date_add(d, interval n day)", "DATEADD(DAY, (n), d)"),
        ("timestamp_sub(t, interval 2 hour)", "DATEADD(HOUR, -2, t)"),
        ("timestamp_diff(a, b, hour)", "TRUNC(TIMESTAMPDIFF(MICROSECOND, b, a) / 3600000000)"),
        ("regexp_contains(a, r'^x\\.')", "(REGEXP_INSTR(a, '^x\\\\.') > 0)"),
        ("parse_date('%Y%m%d', a)", "TO_DATE(a, 'yyyymmDD')"),
        ("date(t)", "TO_DATE(t)"),
        ("unix_seconds(t)", "DATE_PART(EPOCH_SECOND, t)"),
        ("timestamp_seconds(a)", "TO_TIMESTAMP_NTZ(a)"),
        ("approx_quantiles(a, 2)[offset(1)]", "PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY a)"),
    ],
)
def test_proposed_but_not_written_on_snowflake(sql, expected):
    """Written by hand and never executed there."""
    query, fixed, (match,) = on_snowflake(sql)
    assert fixed == query and match.macro == expected and "manual rewrite" in match.support


@pytest.mark.parametrize(
    "sql",
    [
        "string_agg(a, ',') over (partition by b)",
        "string_agg(a, ',' limit 2)",
        "date_trunc(d, week(friday))",
        "timestamp_trunc(t, day, 'Europe/Paris')",
        "date(t, 'Europe/Paris')",
        "farm_fingerprint(a)",
        "net.host(a)",
        "generate_date_array(a, b)",
        "`order`",
    ],
)
def test_what_stays_with_a_human_on_snowflake(sql):
    query, fixed, (match,) = on_snowflake(sql)
    assert fixed == query and "manual rewrite" in match.support and "dbt." not in match.macro
