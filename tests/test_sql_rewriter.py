from __future__ import annotations

import pytest

from dbt_portable.constants import SUPPORT_HARDCODED, SUPPORT_NO_MACRO
from dbt_portable.sql_rewriter import Macro, SqlRewriter


def rewriter(source="bigquery", targets=("duckdb",), coexist=True, broken=(), check=None, render=None):
    return SqlRewriter(
        source,
        targets,
        lambda name: Macro(name not in broken, "compile-verified"),
        coexist,
        compile_check=check or (lambda rewrites: [True] * len(rewrites)),
        render_calls=render,
    )


def fix(expression, **kwargs):
    return rewriter(**kwargs).fix(f"select {expression} from t").removeprefix("select ").removesuffix(" from t")


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("safe_cast(a as int64)", "{{ dbt.safe_cast('a', dbt.type_bigint()) }}"),
        ("cast(a as int64)", "{{ dbt.cast('a', dbt.type_bigint()) }}"),
        ("cast({{ c }} as bool)", "{{ dbt.cast(c, dbt.type_boolean()) }}"),
        ("concat(upper({{ c }}), '-')", "{{ dbt.concat(['upper(' ~ c ~ ')', \"'-'\"]) }}"),
        # BigQuery is (later, earlier), dbt's macro is (earlier, later).
        ("date_diff(a, b, day)", "{{ dbt.datediff('b', 'a', 'day') }}"),
        ("date_diff(a, safe_cast(b as int64), day)", "{{ dbt.datediff(dbt.safe_cast('b', dbt.type_bigint()), 'a', 'day') }}"),
        ("`type`", "{{ adapter.quote('type') }}"),
        ('"plain"', "'plain'"),
        ('"it\'s"', "'{{ dbt.escape_single_quotes(\"it's\") }}'"),
    ],
)
def test_macro_rewrites(sql, expected):
    assert fix(sql) == expected


def test_macro_comes_before_sqlglot():
    def _never(rewrites):
        raise AssertionError("sqlglot was used although a macro works")

    assert "dbt.cast" in fix("cast(a as int64)", check=_never)


def test_coexist_dispatches_on_the_configured_dialects_only():
    fixed = fix("iff(a, 'x', 'y')", source="snowflake", targets=["trino"])
    assert fixed == "{% if target.type == 'snowflake' %}iff(a, 'x', 'y'){% else %}if(a, 'x', 'y'){% endif %}"


def test_coexist_with_several_targets_keeps_unaffected_ones_on_the_source_branch():
    fixed = fix("ifnull(a, b)", targets=["trino", "clickhouse"])
    assert fixed.count("ifnull(a, b)") == 1
    assert "target.type == 'trino'" in fixed or "{% else %}" in fixed
    assert "elif" in fixed or "in ['bigquery'" in fixed


def test_migrate_leaves_no_trace_of_the_source():
    fixed = fix("regexp_contains({{ c }}, r'^a')", coexist=False)
    assert fixed == "REGEXP_MATCHES({{ c }}, '^a')"


def test_migrate_takes_a_single_target():
    with pytest.raises(ValueError, match="single target"):
        rewriter(targets=["duckdb", "trino"], coexist=False)


def test_dispatch_nested_in_a_macro_becomes_a_jinja_expression():
    fixed = fix("concat(if(a, 'x', 'y'), b)")
    assert "{%" not in fixed
    assert "if target.type == 'duckdb' else" in fixed


@pytest.mark.parametrize("targets", [["duckdb"], ["snowflake"], ["clickhouse", "duckdb", "trino"]])
@pytest.mark.parametrize("coexist", [True, False])
def test_rewriting_twice_changes_nothing_more(targets, coexist):
    if not coexist and len(targets) > 1:
        pytest.skip("migrate has a single target")
    text = (
        "{# note: `x` #}select safe_cast(a as int64), concat(b, \"it's\"), `Type`, current_date(),\n"
        "  regexp_contains({{ c }}, r'^\\w'), approx_quantiles(p, 100)[offset(90)], if(a > 1, 'x', 'y') -- it's\n"
        "{% if is_incremental() %}where d > date_sub(e, interval 1 day){% endif %}"
    )
    once = rewriter(targets=targets, coexist=coexist).fix(text)
    assert once != text
    assert "{# note: `x` #}" in once
    assert rewriter(targets=targets, coexist=coexist).fix(once) == once


def test_translation_that_does_not_compile_is_not_written():
    sut = rewriter(check=lambda rewrites: [False] * len(rewrites))
    sql = "select if(a, b, c) from t"
    assert sut.fix(sql) == sql
    (match,) = sut.find(sql)
    assert match.support == SUPPORT_NO_MACRO
    assert "does not compile" in match.macro


def test_nothing_is_written_without_a_compile_check():
    sut = SqlRewriter("bigquery", ["duckdb"], lambda name: Macro(True, "compile-verified"))
    assert sut.fix("select if(a, b, c)") == "select if(a, b, c)"


def test_a_subtraction_is_a_negative_dateadd_where_the_macro_was_right():
    assert fix("date_sub(d, interval 3 day)", targets=["trino"]) == "{{ dbt.dateadd('day', -3, 'd') }}"
    # dbt gives a TIMESTAMP on DuckDB, BigQuery a DATE.
    assert "{% else %}CAST(d + INTERVAL (-3) DAY AS DATE){% endif %}" in fix("date_sub(d, interval 3 day)")


@pytest.mark.parametrize("target", ["clickhouse", "postgres"])
def test_safe_cast_is_left_alone_where_it_would_raise(target):
    sut = rewriter(targets=[target], broken=("safe_cast",))
    sql = "select safe_cast(a as bool)"
    assert sut.fix(sql) == sql
    assert "NULL on failure" in sut.find(sql)[0].macro


def test_float_is_not_cast_to_decimal_where_that_drops_the_fraction():
    fixed = fix("cast(a as float64)", targets=["postgres"])
    assert "%}cast(a as float64){% else %}{{ dbt.cast('a', 'decimal') }}{% endif %}" in fixed
    # DECIMAL(18,3) there: 43.3055 became 43.306
    assert fix("cast(a as float64)", coexist=False) == "CAST(a AS DOUBLE)"
    assert fix("cast(a as float64)", targets=["snowflake"], coexist=False) == "CAST(a AS DOUBLE)"


def test_lowercase_identifier_is_not_quoted_for_snowflake():
    assert fix("`type`", targets=["snowflake"]) == "`type`"
    assert fix("`TYPE`", targets=["snowflake"]) == "{{ adapter.quote('TYPE') }}"


@pytest.mark.parametrize("sql", ["parse_date({{ fmt }}, d)", "parse_date(f, d)", "my_udf(a)", "date_trunc(d, week(friday))"])
def test_what_cannot_be_checked_is_left_alone(sql):
    assert fix(sql) == sql


def test_control_flow_inside_a_call_is_left_alone():
    sql = "concat(a, {% if x %}b{% else %}c{% endif %})"
    assert fix(sql) == sql


def test_quantile_is_the_hand_written_rewrite():
    (match,) = rewriter().find("select approx_quantiles(p, 100)[offset(90)]")
    assert (match.support, match.confidence) == (SUPPORT_HARDCODED, "run-verified")
    assert fix("approx_quantiles(p, 100)[offset(90)]", coexist=False) == "QUANTILE_DISC(p, 0.9)"
    distinct = "approx_quantiles(distinct p, 100)[offset(90)]"
    assert fix(distinct) == distinct


def test_operator_replacing_a_call_gets_parentheses():
    sql = "regexp_contains(a, r'x') = b"
    assert fix(sql, targets=["postgres"], coexist=False) == "(a ~ 'x') = b"
    assert fix(sql, coexist=False) == "REGEXP_MATCHES(a, 'x') = b"


def _render(calls):
    """A dbt that only knows these macros, on DuckDB."""
    env = {"dbt": _Dbt, "api": _Api, "adapter": _Adapter}
    return [eval(call.replace("~", "+"), {}, env) for call in calls]  # noqa: S307 — calls built by the rewriter


class _Adapter:
    quote = staticmethod(lambda name: f'"{name}"')


class _Api:
    class Column:
        translate_type = staticmethod(lambda name: {"string": "TEXT"}.get(name, name))


class _Dbt:
    type_bigint = staticmethod(lambda: "bigint")
    safe_cast = staticmethod(lambda field, to: f"try_cast({field} as {to})")
    cast = staticmethod(lambda field, to: f"cast({field} as {to})")
    dateadd = staticmethod(lambda part, n, date: f"({date} + interval {n} {part})")


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("ifnull(safe_cast(a as int64), 0)", "COALESCE(try_cast(a as bigint), 0)"),
        ("cast(date_add(d, interval 1 day) as string)", "cast(CAST(d + INTERVAL (1) DAY AS DATE) as TEXT)"),
        # The author's own Jinja has no value here: it stays where it was.
        ("cast({{ c }} as string)", "cast({{ c }} as TEXT)"),
        ("cast(upper({{ c }}) as string)", "cast(upper({{ c }}) as TEXT)"),
        ("cast(if(a, {{ c }}, 1) as string)", "cast(CASE WHEN a THEN {{ c }} ELSE 1 END as TEXT)"),
        ("`type`", '"type"'),
    ],
)
def test_migrate_writes_the_sql_of_the_macro(sql, expected):
    assert fix(sql, coexist=False, render=_render) == expected


def test_coexist_keeps_the_macro():
    assert fix("cast(a as string)", render=_render).startswith("{{ dbt.cast(")


@pytest.mark.parametrize("rendered", [None, "cast(lost as TEXT)"])
def test_migrate_keeps_a_macro_it_cannot_render(rendered):
    fixed = fix("cast({{ c }} as string)", coexist=False, render=lambda calls: [rendered] * len(calls))
    assert fixed == "{{ dbt.cast(c, api.Column.translate_type('string')) }}"


def test_migrate_renders_each_macro_once_for_all_files():
    batches = []

    def _count(calls):
        batches.append(calls)
        return _render(calls)

    migrate = rewriter(coexist=False, render=_count)
    texts = ["select cast(a as string)", "select cast(a as string), cast(b as string)"]
    migrate.prepare(texts)
    assert [migrate.fix(t) for t in texts] == ["select cast(a as TEXT)", "select cast(a as TEXT), cast(b as TEXT)"]
    assert [len(batch) for batch in batches] == [2]


def test_qualify_is_reported_where_it_does_not_exist():
    query = "select a from t qualify row_number() over (order by a nulls first) = 1"
    assert [m.kind for m in rewriter(targets=["trino", "postgres"], coexist=True).find(query)] == ["QUALIFY"]
    assert rewriter(targets=["duckdb", "snowflake"]).find(query) == []


def test_star_except():
    query = "select * except (a) replace (b as c) from t"
    assert rewriter(coexist=False).fix(query) == "select * exclude (a) replace (b as c) from t"
    assert rewriter(targets=["clickhouse"], coexist=False).find(query) == []
    kinds = [m.kind for m in rewriter(targets=["trino"]).find(query)]
    assert kinds == ["* EXCEPT (...)", "* REPLACE (...)"]


def test_sqlglot_failing_on_a_function_does_not_stop_the_run():
    assert rewriter().find("select datetime(a) from t")


def test_sql_in_a_jinja_string_is_reported():
    from dbt_portable.jinja_strings import JinjaStringRule

    rule = JinjaStringRule("bigquery", ["trino"])
    (match,) = rule.find("select {{ my_macro('ifnull(a, b)') }} from t")
    assert match.snippet == "'ifnull(a, b)'" and "ifnull differs on trino" in match.macro
    for fine in (
        "{{ my_macro('coalesce(a, b)') }}",
        "{{ exceptions.raise_compiler_error('ifnull(a, b)') }}",
        "{{ m('ifnull(a, b)' if target.type == 'bigquery' else 'coalesce(a, b)') }}",
        "{# {{ m('ifnull(a, b)') }} #}",
    ):
        assert rule.find(fine) == []


def test_each_target_gets_the_version_proven_for_it():
    """A macro is right on DuckDB and wrong on Postgres: neither has to give up."""
    fixed = fix("safe_cast(a as int64)", targets=["duckdb", "postgres"])
    assert "{% elif target.type == 'duckdb' %}{{ dbt.safe_cast('a', dbt.type_bigint()) }}" in fixed
    assert "PG_INPUT_IS_VALID" in fixed


def test_what_is_inside_is_converted_even_if_the_call_around_it_is_not():
    """DuckDB reads `round` as BigQuery does, not the `safe_divide` in it."""
    fixed = fix("round(safe_divide(a, b), 2)", targets=["duckdb", "clickhouse"])
    assert "{% if target.type == 'bigquery' %}round(safe_divide(a, b), 2)" in fixed
    assert "target.type == 'duckdb' %}round(CASE WHEN" in fixed and fixed.count("safe_divide") == 1


_ENGINES = ["bigquery", "clickhouse", "duckdb", "postgres", "snowflake", "trino"]
_PAIRS = [(source, target) for source in _ENGINES for target in _ENGINES if source != target]


def _null_tool(source, *targets, coexist=False):
    works = Macro(True, "compile-verified")
    return SqlRewriter(source, targets, lambda name: works, coexist, lambda rewrites: [True] * len(rewrites))


@pytest.mark.parametrize(("source", "target"), _PAIRS)
@pytest.mark.parametrize("dbt_type", ["{{ dbt.type_string() }}", "{{dbt.type_float()}}", "{{ dbt.type_timestamp() }}"])
def test_a_null_with_a_type_from_dbt(source, target, dbt_type):
    """NULL whatever the type is. ClickHouse refuses it when the type isn't Nullable."""
    query = f"select cast(null as {dbt_type}) as a, coalesce(b, cast(null as {dbt_type})) as b from t"
    tool = _null_tool(source, target)
    if target == "clickhouse":
        assert not [m for m in tool.find(query) if "manual" in m.support]
        assert tool.fix(query).count(f"CAST(NULL AS Nullable({dbt_type}))") == 2
    else:
        assert tool.find(query) == []


@pytest.mark.parametrize("target", ["bigquery", "trino"])
def test_a_null_with_a_double_colon_becomes_a_cast(target):
    fixed = _null_tool("duckdb", target).fix("select null::{{ dbt.type_string() }} as a from t")
    assert fixed == "select CAST(NULL AS {{ dbt.type_string() }}) as a from t"


def test_a_null_only_changes_for_clickhouse_when_both_must_work():
    tool = _null_tool("duckdb", "postgres", "clickhouse", coexist=True)
    fixed = tool.fix("select cast(null as {{ dbt.type_string() }}) as a from t")
    assert "target.type in ['duckdb', 'postgres'] %}cast(null as {{ dbt.type_string() }})" in fixed
    assert "{% else %}CAST(NULL AS Nullable({{ dbt.type_string() }})){% endif %}" in fixed


@pytest.mark.parametrize("sql", ["cast(a as {{ dbt.type_float() }})", "cast(null as {{ my_type }})"])
def test_a_column_or_an_unknown_type_is_still_reported(sql):
    """FLOAT has 4 bytes or 8, and `my_type` may be an array, which can't be Nullable."""
    found = _null_tool("duckdb", "clickhouse").find(f"select {sql} as a from t")
    assert found and all("manual" in m.support for m in found)


@pytest.mark.parametrize("sql", ["cast(a as {{ dbt.type_float() }})", "a::{{ dbt.type_float() }}"])
@pytest.mark.parametrize(("source", "target"), [("duckdb", "postgres"), ("postgres", "duckdb"), ("duckdb", "trino")])
def test_a_float_from_dbt_that_changes_size_is_reported(source, target, sql):
    """16777217 becomes 16777216 with 4 bytes: executed on DuckDB, ClickHouse, Postgres and Trino."""
    query = f"select {sql} as r from t"
    tool = _null_tool(source, target)
    (found,) = tool.find(query)
    assert "manual" in found.support
    assert "4 bytes" in found.macro and "8" in found.macro
    assert tool.fix(query) == query


@pytest.mark.parametrize("dbt_type", ["type_int", "type_string"])
def test_the_other_types_from_dbt_are_the_same_on_duckdb_and_postgres(dbt_type):
    assert _null_tool("duckdb", "postgres").find(f"select cast(a as {{{{ dbt.{dbt_type}() }}}}) as r from t") == []


def _safe_cast_is_a_cast_on(*dialects, targets=("duckdb",), coexist=True):
    macro = Macro(False, "compile-verified", frozenset(dialects))
    return SqlRewriter("bigquery", list(targets), lambda name: macro, coexist, compile_check=lambda r: [True] * len(r))


@pytest.mark.parametrize(
    ("coexist", "expected"),
    [
        (True, "{% if target.type == 'bigquery' %}safe_cast(a as int64){% else %}TRY_CAST(a AS BIGINT){% endif %}"),
        (False, "TRY_CAST(a AS BIGINT)"),
    ],
)
def test_an_execution_does_not_stand_for_an_adapter_whose_safe_cast_is_a_cast(coexist, expected):
    """dbt-duckdb 1.11.1, what Python 3.10 installs, renders `dbt.safe_cast` as `cast`. Executed with 1.12.0."""
    tool = _safe_cast_is_a_cast_on("duckdb", coexist=coexist)
    assert tool.fix("select safe_cast(a as int64) from t") == f"select {expected} from t"


def test_a_safe_cast_that_is_a_cast_on_another_dialect_keeps_the_macro_where_it_works():
    tool = _safe_cast_is_a_cast_on("postgres", targets=("duckdb", "postgres"))
    fixed = tool.fix("select safe_cast(a as int64) from t")
    assert "{% elif target.type == 'duckdb' %}{{ dbt.safe_cast(" in fixed
