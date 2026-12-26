"""DuckDB divides and averages decimals in floating point: `round`, `floor`, `ceil` and an integer cast can then
give another value than BigQuery, Postgres and Trino."""

from __future__ import annotations

import pytest

from dbt_portable import audit
from dbt_portable.findings import Finding
from dbt_portable.sql_rewriter import ALIAS_FIRST, ON_THE_EDGE, Macro, SqlRewriter

TYPES = {"price": "numeric", "ratio": "float64", "qty": "int64"}
CUT = ["round(price / 100, 2)", "round(avg(price), 2)", "floor(price / 3)", "ceil(price / 0.7)", "cast(price / 3 as int)"]
#: Postgres only.
SHORT = "(price / 3)::int"


def said(source, target, sql, types=TYPES):
    macro = Macro(True, "compile-verified")
    tool = SqlRewriter(source, [target], lambda name: macro, False, lambda r: [True] * len(r), types=types)
    return any(ON_THE_EDGE in v.caveat for m in tool.find(f"select {sql} as r from t") for v in m.evidence.values())


@pytest.mark.parametrize("source", ["bigquery", "postgres", "trino"])
@pytest.mark.parametrize("sql", CUT)
def test_a_cut_decimal_division_is_said_towards_duckdb(source, sql):
    if source == "bigquery":
        sql = sql.replace(" as int)", " as int64)")
        if sql.startswith("round("):
            pytest.skip("said already: a rounded division is, towards every target")
    assert said(source, "duckdb", sql)


def test_the_short_cast_is_said():
    assert said("postgres", "duckdb", SHORT)


def test_an_unknown_type_is_said():
    assert said("postgres", "duckdb", "round(a / b, 2)", types={})


@pytest.mark.parametrize("sql", ["round(ratio / 100, 2)", "round(price, 2)", "price / 100", "round(qty / qty, 2)"])
def test_nothing_to_say_without_a_cut_decimal_division(sql):
    assert not said("postgres", "duckdb", sql)


@pytest.mark.parametrize(
    ("source", "target"), [("postgres", "trino"), ("postgres", "bigquery"), ("trino", "postgres"), ("duckdb", "duckdb")]
)
def test_nothing_to_say_between_dialects_that_divide_alike(source, target):
    assert not said(source, target, "round(price / 100, 2)")


@pytest.mark.parametrize(
    ("source", "target"),
    [("duckdb", "postgres"), ("clickhouse", "trino"), ("postgres", "clickhouse"), ("postgres", "snowflake")],
)
@pytest.mark.parametrize("sql", ["round(price / 100, 2)", "ceil(price / 0.7)"])
def test_a_cut_division_is_said_both_ways(source, target, sql):
    assert said(source, target, sql)


@pytest.mark.parametrize(
    ("source", "target", "sql", "notice"),
    [
        ("postgres", "duckdb", "select round(avg(price), 2) as r from t", ON_THE_EDGE),
        ("duckdb", "clickhouse", "select a + 1 as b, b * 2 as c from t", ALIAS_FIRST),
    ],
)
def test_the_report_shows_a_notice_that_names_no_engine(tmp_path, source, target, sql, notice):
    """What the user reads: a notice kept on the finding was left out of the report."""
    macro = Macro(True, "compile-verified")
    tool = SqlRewriter(source, [target], lambda name: macro, False, lambda r: [True] * len(r), types=TYPES)
    findings = [
        Finding(tmp_path / "models/a.sql", m.line, m.kind, m.snippet, m.macro, m.support, m.confidence, evidence=m.evidence)
        for m in tool.find(sql)
    ]
    report = audit.build(
        command="migrate", project_dir=tmp_path, source=source, targets=[target], files=[], findings=findings, changes=[]
    )
    text = audit.to_markdown(report)

    assert "## Rewritten, but to check" in text and audit._cell(notice) in text
