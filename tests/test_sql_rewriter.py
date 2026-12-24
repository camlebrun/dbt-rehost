from __future__ import annotations

import pytest

from dbt_portable.constants import SUPPORT_HARDCODED, SUPPORT_NO_MACRO
from dbt_portable.hardcoded import Hardcoded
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
        ("date_sub(d, interval 3 day)", "{{ dbt.dateadd('day', -3, 'd') }}"),
        # BigQuery is (later, earlier), dbt's macro is (earlier, later).
        ("date_diff(a, b, day)", "{{ dbt.datediff('b', 'a', 'day') }}"),
        ("date_diff(a, date_add(b, interval 1 day), day)", "{{ dbt.datediff(dbt.dateadd('day', 1, 'b'), 'a', 'day') }}"),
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
    assert fixed == "{% if target.type == 'snowflake' %}iff(a, 'x', 'y'){% else %}IF(a, 'x', 'y'){% endif %}"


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


@pytest.mark.parametrize("target", ["clickhouse", "postgres"])
def test_safe_cast_is_left_alone_where_it_would_raise(target):
    sut = rewriter(targets=[target], broken=("safe_cast",))
    sql = "select safe_cast(a as int64)"
    assert sut.fix(sql) == sql
    assert "NULL on failure" in sut.find(sql)[0].macro


def test_float_is_not_cast_to_decimal_where_that_drops_the_fraction():
    assert fix("cast(a as float64)") == "{{ dbt.cast('a', 'decimal') }}"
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
    assert fix("approx_quantiles(p, 100)[offset(90)]", coexist=False) == "quantile_cont(p, 0.9)"
    distinct = "approx_quantiles(distinct p, 100)[offset(90)]"
    assert fix(distinct) == distinct


def test_hand_written_rewrite_needs_evidence():
    with pytest.raises(ValueError, match="evidence"):
        Hardcoded(render=lambda node: "x", evidence=" ")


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
        ("cast(date_add(d, interval 1 day) as string)", "cast((d + interval 1 day) as TEXT)"),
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
