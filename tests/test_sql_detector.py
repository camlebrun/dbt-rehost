"""Detection: what is reported, whatever the rewrite."""

from __future__ import annotations

import pytest

from dbt_portable.constants import SUPPORT_MANUAL
from dbt_portable.function_probe import FUNCTION_CANDIDATES
from dbt_portable.sql_detector import MACRO_BY_NODE, NO_EQUIVALENT
from dbt_portable.sql_rewriter import Macro, SqlRewriter

DIALECTS = ["bigquery", "clickhouse", "duckdb", "postgres", "snowflake", "trino"]


def find(sql, source="bigquery", target="duckdb"):
    return SqlRewriter(source, [target], lambda name: Macro(True, "compile-verified")).find(sql)


def snippets(sql, source="bigquery", target="duckdb"):
    return [m.snippet for m in find(sql, source, target)]


@pytest.mark.parametrize("target", [d for d in DIALECTS if d != "bigquery"])
def test_portable_sql_is_not_reported(target):
    sql = "select sum(x), Count(*), coalesce(abs(a), b), row_number() over (order by a nulls first) from t where x in (1, 2)"
    assert snippets(sql, target=target) == []


@pytest.mark.parametrize("source", DIALECTS)
@pytest.mark.parametrize("target", DIALECTS)
def test_every_pair_can_be_scanned(source, target):
    find("select cast(a as decimal(18, 3)), current_timestamp from {{ ref('x') }}", source, target)


def test_snowflake_source_is_scanned():
    sql = "select iff(a > 1, b, c), a.b::int, parse_json(j):foo::string, dateadd(day, 1, d) from t"
    found = snippets(sql, "snowflake", "bigquery")
    for expected in ("iff(a > 1, b, c)", "a.b::int", "parse_json(j):foo::string", "dateadd(day, 1, d)"):
        assert expected in found


def test_double_colon_is_fine_where_supported():
    assert snippets("select a::int from t", "snowflake", "duckdb") == []


def test_lenient_target_parser_is_not_trusted():
    # sqlglot's DuckDB parser accepts SAFE_CAST, DuckDB doesn't.
    assert snippets("select safe_cast(a as int64) from t") == ["safe_cast(a as int64)"]


def test_macro_with_risky_arguments_is_reported_only():
    (match,) = find("select date_trunc(d, week(friday)) from t")
    assert (match.support, match.confidence) == (SUPPORT_MANUAL, "compile-verified")
    assert match.macro == "dbt.date_trunc(datepart, date)"


@pytest.mark.parametrize("target", ["clickhouse", "trino"])
@pytest.mark.parametrize("sql", ["approx_quantiles(distinct p, 100)[offset(50)]", "cast(x as bignumeric(20, 4))"])
def test_translation_known_to_be_wrong_is_never_suggested(sql, target):
    (match,) = find(f"select {sql} from t", target=target)
    assert match.macro == NO_EQUIVALENT


@pytest.mark.parametrize(("source", "target"), [("bigquery", "snowflake"), ("snowflake", "duckdb")])
def test_snowflake_regexp_like_matches_the_whole_string(source, target):
    function = "regexp_contains" if source == "bigquery" else "regexp_like"
    (match,) = find(f"select {function}(a, 'x') from t", source, target)
    assert "REGEXP_INSTR" in match.macro if source == "bigquery" else match.macro == NO_EQUIVALENT


def test_nested_problem_is_reported_once_where_it_is():
    assert snippets("select coalesce(regexp_contains(a, r'x'), false) from t") == ["regexp_contains(a, r'x')"]


def test_foreign_quotes():
    assert snippets("select `type`, \"it's\" from t") == ["`type`", "\"it's\""]
    assert snippets("select `type` from t", target="clickhouse") == []


def test_jinja_comments_and_dispatched_sql_are_skipped():
    sql = "{# initcap(a) #} {% if target.type == 'bigquery' %}initcap(a){% else %}b{% endif %} {{ dbt.length('a') }}"
    assert snippets(sql) == []


def test_jinja_control_flow_does_not_hide_findings():
    sql = "select {% for c in cols %}\n  date_trunc({{ c }}, month){% if not loop.last %},{% endif %}{% endfor %} from t"
    (match,) = find(sql)
    assert (match.line, match.snippet) == (2, "date_trunc({{ c }}, month)")


def test_within_group_is_not_a_function():
    found = snippets("select listagg(a, ',') within group (order by a) from t", "snowflake", "bigquery")
    assert found == ["listagg(a, ',') within group (order by a)"]  # one finding: the call and its order


def test_unknown_function_and_unreadable_file_are_reported():
    (match,) = find("select my_udf(a) from t")
    assert "unknown to sqlglot" in match.macro
    (match,) = find("select 'unterminated")
    assert match.kind == "file not checked"


def test_every_mapped_macro_is_probed():
    assert set(MACRO_BY_NODE.values()) <= set(FUNCTION_CANDIDATES)
