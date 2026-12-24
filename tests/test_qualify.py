"""QUALIFY becomes a subquery where the target doesn't have it, or is reported with the reason."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).parents[1] / "conformance"))

from dbt_portable.evidence import Verdict
from dbt_portable.qualify import QUERIES_PATH, executed_queries
from dbt_portable.sql_rewriter import Macro, SqlRewriter

CASES = yaml.safe_load((Path(__file__).parents[1] / "conformance" / "queries.yml").read_text(encoding="utf-8"))
PROVEN = Verdict("native", "run-verified", engine="an engine", date="2026-12-24")


def tool(source="duckdb", *targets, coexist=False, queries=lambda source, target: PROVEN):
    macro = Macro(True, "compile-verified")
    targets = targets or ("trino",)
    return SqlRewriter(source, targets, lambda name: macro, coexist, lambda r: [True] * len(r), queries=queries)


def advice(sql, **kwargs):
    found = [m for m in tool(**kwargs).find(sql) if m.kind == "QUALIFY"]
    assert found and all("manual" in m.support for m in found), found
    return " ".join(m.macro for m in found)


def test_the_text_of_the_model_is_kept():
    sql = """{{ config(materialized='table') }}

with source as (
    select a, b, day from {{ ref('raw') }} -- everything
)

select
    a, -- the key
    {# a note #}
    b
from source
{% if is_incremental() %}
where day > (select max(day) from {{ this }})
{% endif %}
qualify
    row_number() over (
        partition by a -- one per key
        order by day desc
    ) = 1
"""
    assert tool().fix(sql) == """{{ config(materialized='table') }}

with source as (
    select a, b, day from {{ ref('raw') }} -- everything
)

select a, b
from (
select
    a, -- the key
    {# a note #}
    b
, (row_number() over (
        partition by a -- one per key
        order by day desc
    ) = 1) as dbt_portable_kept
from source
{% if is_incremental() %}
where day > (select max(day) from {{ this }})
{% endif %}
) as dbt_portable_rows
where dbt_portable_kept
"""


def test_what_is_in_the_condition_is_converted_too():
    fixed = tool("bigquery", "trino").fix("select a from t qualify row_number() over (partition by b order by c) = 1")
    assert "order by c nulls first) = 1) as dbt_portable_kept" in fixed


def test_a_condition_on_an_alias_filters_outside():
    sql = "select a, row_number() over (partition by b order by c desc) as n from t qualify n <= 2"
    fixed = tool().fix(sql)
    assert fixed.startswith("select a, n\nfrom (\n") and fixed.endswith(") as dbt_portable_rows\nwhere n <= 2")
    assert "dbt_portable_kept" not in fixed


def test_a_trailing_comma_is_not_doubled():
    assert ", ," not in " ".join(tool().fix("select a, b, from t qualify row_number() over (order by a) = 1").split())


def test_a_reserved_name_is_quoted_outside():
    """`select user from (...)` is the connected user on Postgres, not the column."""
    fixed = tool("duckdb", "postgres").fix('select a as "user", b as "Total" from t qualify row_number() over (order by b) = 1')
    assert fixed.startswith('select "user", "Total"\nfrom (')


def test_each_query_of_the_same_file():
    one = "select a from t qualify row_number() over (partition by b order by c desc) = 1"
    fixed = tool().fix(f"with x as ({one}), y as (select a from x union all {one}) select * from y")
    assert fixed.lower().count("qualify") == 0 and fixed.count("where dbt_portable_kept") == 2
    nested = f"select a from ({one.replace('from t', 'from t as inside')}) as q qualify row_number() over (order by a) = 1"
    assert tool().fix(nested).count("where dbt_portable_kept") == 2


@pytest.mark.parametrize(
    ("sql", "why"),
    [
        ("select * from t qualify {w}", "list the columns"),
        ("select t.*, a from t qualify {w}", "list the columns"),
        ("select a, upper(b) from t qualify {w}", "a name to every column"),
        ("select a, b as A from t qualify {w}", "twice"),
        ("select distinct a from t qualify {w}", "DISTINCT"),
        ("select a from t qualify {w} order by a limit 2", "after"),
        ("select a from t qualify {w} limit 2", "after"),
        ("select -a as a from t qualify {w}", "`a`"),
        ("select a, upper(b) as k from t qualify row_number() over (partition by k order by a) = 1", "`k`"),
        ("select a, row_number() over (order by b) as n from t qualify n = 1 and {w}", "`n`"),
        ("select a, {{% if x %}}b,{{% endif %}} c from t qualify {w}", "Jinja"),
        ("select a, {{{{ my_columns() }}}} from t qualify {w}", "Jinja"),
        ("select a from t {{% if x %}} qualify {w} {{% endif %}}", "Jinja"),
        ("select a from t {{% if x %}}where b qualify {w} {{% else %}} qualify b {{% endif %}}", "Jinja"),
        ("select dbt_portable_kept from t qualify {w}", "dbt_portable_kept"),
        ("from t select a qualify {w}", "outer SELECT"),
    ],
)
def test_what_could_give_other_rows_is_reported(sql, why):
    query = sql.format(w="row_number() over (partition by b order by a) = 1")
    assert why in advice(query)
    assert "qualify" in tool().fix(query)


def test_coexist_and_what_was_never_executed_are_reported():
    sql = "select a from t qualify row_number() over (partition by b order by a) = 1"
    assert "outer SELECT" in advice(sql, coexist=True)
    assert "never executed" in advice(sql, queries=lambda source, target: None)


def test_a_target_that_has_qualify_keeps_it():
    sql = "select a from t qualify row_number() over (partition by b order by a) = 1"
    assert not [m for m in tool("duckdb", "snowflake").find(sql) if m.kind == "QUALIFY"]


@pytest.mark.parametrize(
    ("source", "sql", "said"),
    [
        ("duckdb", "select a from t qualify row_number() over (partition by a, day order by day desc) = 1", "any of them"),
        ("duckdb", "select a from t qualify row_number() over (partition by a) = 1", "any of them"),
        ("duckdb", "select a from t qualify row_number() over (partition by a order by day desc) = 1", None),
        ("duckdb", "select a from t qualify rank() over (partition by a) = 1", None),  # they are all kept
        ("duckdb", "select a, row_number() over (partition by a order by b) as n from t qualify n = 1", "already has"),
        ("clickhouse", "select a, row_number() over (partition by a order by b) as n from t qualify n = 1", None),
    ],
)
def test_what_the_sql_does_not_tell_is_said(source, sql, said):
    (found,) = [m for m in tool(source).find(sql) if m.kind == "QUALIFY"]
    assert "manual" not in found.support and found.confidence == "run-verified"
    caveat = found.evidence["trino"].caveat
    assert (said in caveat) if said else caveat == ""


@pytest.mark.parametrize("sql", CASES["reported"])
def test_the_queries_that_an_obvious_subquery_gets_wrong_are_reported(sql):
    assert advice(sql)


@pytest.mark.parametrize("sql", CASES["rewritten"])
def test_the_executed_queries_are_rewritten(sql):
    assert "qualify" not in tool().fix(sql).lower()


def test_the_stored_queries_are_the_ones_of_today():
    stored = json.loads(QUERIES_PATH.read_text(encoding="utf-8"))
    assert {"clickhouse", "duckdb", "snowflake"} <= set(stored)
    for source, targets in stored.items():
        assert set(targets) == {"postgres", "trino"}
        for target, result in targets.items():
            assert result["cases"] == CASES["rewritten"] and result["different"] == {}, (source, target)
            assert executed_queries(source, target).confidence == (
                "emulator-verified" if source == "snowflake" else "run-verified"
            )
    assert executed_queries("duckdb", "redshift") is None
