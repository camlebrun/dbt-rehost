"""From BigQuery, nothing differs in silence: what was never executed on the target is reported.
The values themselves are checked by `conformance/run.py`."""

from __future__ import annotations

import sys
from importlib.metadata import requires, version
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "conformance"))

import run

from dbt_portable.dialects import dialect_sql
from dbt_portable.evidence import NATIVE, Verdict, function_key
from dbt_portable.sql_detector import parse
from dbt_portable.sql_rewriter import Macro, SqlRewriter

TARGETS = list(run.ENGINES)


def tool(*targets, coexist=False, **options):
    macro = Macro(True, "compile-verified")
    return SqlRewriter("bigquery", list(targets), lambda name: macro, coexist, lambda r: [True] * len(r), **options)


def test_each_column_is_null_next_to_a_value():
    """`greatest(7, null)` gave 7 on Postgres: the only NULLs were in a row with nothing else."""
    names = list(run.CASES["columns"])
    mixed = [row for row in run.CASES["rows"] if any(v is not None for v in row[2:])]
    never = {name for i, name in enumerate(names) if all(row[i] is not None for row in mixed)}
    assert never == {"id", "g"}  # the keys


@pytest.mark.parametrize("coexist", [False, True])
@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("sql", ["bit_count(a)", "format_date('%V', a)", "substr(a, b, 2)", "cast(a as numeric(9, 1))"])
def test_a_function_never_executed_is_left_to_a_human(target, sql, coexist):
    query = f"select {sql} as r from t"
    rewriter = tool(target, coexist=coexist)
    (match,) = rewriter.find(query)
    assert "manual rewrite" in match.support and rewriter.fix(query) == query


def test_the_report_says_that_it_was_never_executed():
    (match,) = tool("postgres").find("select format_date('%V', d) from t")
    assert match.macro.startswith("never executed from bigquery to postgres: ")


@pytest.mark.parametrize("target", TARGETS)
def test_what_changes_at_each_run_cannot_have_a_case(target):
    assert not any("never executed" in m.macro for m in tool(target).find("select current_timestamp() as a, current_date() as b"))


def test_a_registered_strategy_is_still_written():
    class Strategy:
        def rewrite(self, node, target):
            return "mine()", "run-verified"

    assert tool("postgres", strategies=[Strategy()]).fix("select bit_count(a) from t") == "select mine() from t"


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("substr(s, 0, 2)", "substr(s, 2, 3)"),
        ("a in unnest([1, 2])", "a in unnest(b)"),
        ("a in unnest([1, 2])", "a in (1, 2)"),
        ("unnest([1, 2])", "unnest(b)"),
    ],
)
def test_a_shape_that_changes_the_result_has_its_own_evidence(one, other):
    assert function_key(parse(one, "bigquery")) != function_key(parse(other, "bigquery"))


@pytest.mark.parametrize("target", TARGETS)
def test_an_array_searched_for_a_value(target):
    """BigQuery alone reads `in unnest(...)`: a list becomes one, a column stays."""
    query = "select a from t where a in unnest(tags) and b in unnest([])"
    found = tool(target).find(query)
    assert len(found) == 2 and all("manual rewrite" in m.support for m in found) and tool(target).fix(query) == query


@pytest.mark.parametrize("coexist", [False, True])
def test_a_list_searched_for_a_value_is_written_as_a_list(coexist):
    proven = tool("postgres", coexist=coexist, evidence=lambda target, key: Verdict(NATIVE, "run-verified"))
    query = "select a from t where a not in unnest(['x', \"y\"]) and b in unnest([{{ ids }}])"
    assert proven.fix(query) == "select a from t where a not in ('x', 'y') and b in ({{ ids }})"


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("trino", "UNNEST(ARRAY[1, 2]) AS _x(x)"),
        ("clickhouse", "(SELECT arrayJoin([1, 2]) AS x) AS _x"),
        ("snowflake", "(SELECT value::BIGINT AS x FROM TABLE(FLATTEN(INPUT => [1, 2]))) AS _x"),
        ("postgres", "UNNEST(ARRAY[1, 2]) as x"),
        ("duckdb", "UNNEST([1, 2]) AS _x(x)"),
    ],
)
def test_the_items_of_a_list(target, expected):
    assert tool(target).fix("select x from unnest([1, 2]) as x where x > 1") == f"select x from {expected} where x > 1"


@pytest.mark.parametrize("target", ["clickhouse", "snowflake"])
@pytest.mark.parametrize("sql", ["t, unnest(t.tags) as x", "t cross join unnest([t.a]) as x", "unnest([1.5]) as x, unnest(c) y"])
def test_an_array_that_a_subquery_cannot_read_is_left_to_a_human(target, sql):
    found = tool(target).find(f"select x from {sql}")
    assert any("manual rewrite" in m.support for m in found)


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("alias", ["", " x", " as x"])
def test_with_offset_is_reported(target, alias):
    query = f"select x, i from unnest([1, 2]){alias} with offset as i"
    (match,) = tool(target).find(query)
    assert match.kind == "UNNEST(...) WITH OFFSET" and tool(target).fix(query) == query


@pytest.mark.parametrize(
    ("source", "target", "sql", "manual"),
    [
        ("bigquery", "snowflake", "last_value(a) over (partition by c order by b)", True),
        ("bigquery", "snowflake", "last_value(a) over w", True),
        ("trino", "snowflake", "last_value(a) over (order by b)", True),
        ("snowflake", "trino", "last_value(a) over (order by b)", True),
        ("bigquery", "snowflake", "last_value(a) over (order by b rows between unbounded preceding and current row)", False),
        ("bigquery", "snowflake", "last_value(a) over (partition by c)", False),
        ("bigquery", "snowflake", "first_value(a) over (order by b)", False),
        ("bigquery", "postgres", "last_value(a) over (order by b)", False),
    ],
)
def test_snowflake_reads_the_whole_group_without_a_frame(source, target, sql, manual):
    macro = Macro(True, "compile-verified")
    found = SqlRewriter(source, [target], lambda name: macro, False, lambda r: [True] * len(r)).find(f"select {sql} as r from t")
    assert any("without a frame" in m.kind for m in found) is manual


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("duckdb", "first_value(a ignore nulls) over (partition by b order by c)"),
        ("trino", "first_value(a) ignore nulls over (partition by b order by c)"),
        ("postgres", "(array_agg(a) filter (where a is not null) over (partition by b order by c))[1]"),
    ],
)
def test_clickhouse_skips_null_in_first_value(target, expected):
    types = {"a": "string", "b": "int64", "c": "int64"}
    macro = Macro(True, "compile-verified")
    sut = SqlRewriter("clickhouse", [target], lambda name: macro, False, lambda r: [True] * len(r), types=types)
    assert sut.fix("select first_value(a) over (partition by b order by c) as r from t") == f"select {expected} as r from t"


@pytest.mark.parametrize("target", ["postgres", "clickhouse"])
def test_greatest_is_null_as_soon_as_one_is(target):
    assert dialect_sql(parse("greatest(a, b + 1)", "bigquery"), target, False) == (
        "CASE WHEN a IS NULL OR (b + 1) IS NULL THEN NULL ELSE GREATEST(a, b + 1) END"
    )


@pytest.mark.parametrize("target", TARGETS)
def test_position_0_is_the_first_character(target):
    written = dialect_sql(parse("substr(s, 0, 2)", "bigquery"), target, False)
    assert written and "1" in written and "0" not in written


def test_sqlglot_is_the_version_that_was_measured():
    """Another minor version writes other SQL than the one executed by `conformance/`."""
    (wanted,) = [r for r in requires("dbt-portable") or [] if r.startswith("sqlglot")]
    assert wanted.replace(" ", "") == "sqlglot~=" + ".".join(version("sqlglot").split(".")[:2]) + ".0"
