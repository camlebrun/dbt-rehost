"""From any source, what is known to return another value is reported or written right."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "conformance"))

import pairs
import run

from dbt_portable.sql_rewriter import Macro, SqlRewriter

PAIRS = Path(pairs.__file__).with_name("evidence_pairs.json")


def tool(source, target):
    macro = Macro(True, "compile-verified")
    return SqlRewriter(source, [target], lambda name: macro, False, lambda rewrites: [True] * len(rewrites))


def outcome(source, target, sql):
    query = f"select {sql} as r from t"
    rewriter = tool(source, target)
    manual = any("manual" in match.support for match in rewriter.find(query))
    return "manual" if manual else rewriter.fix(query).removeprefix("select ").removesuffix(" as r from t")


@pytest.mark.parametrize("source", ["duckdb", "postgres", "snowflake", "trino"])
@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("upper(s)", "upperUTF8(s)"),
        ("lower(s)", "lowerUTF8(s)"),
        ("reverse(s)", "reverseUTF8(s)"),
        ("right(s, 1)", "rightUTF8(s, 1)"),
        ("a = 7", "toBool(a = 7)"),
        ("a between 1 and 8", "toBool(a BETWEEN 1 AND 8)"),
        ("s like 'H%'", "toBool(s LIKE 'H%')"),
        ("s is null", "toBool(s IS NULL)"),
        ("a = 1 and b = 2", "toBool(a = 1 AND b = 2)"),
    ],
)
def test_the_rule_proven_for_clickhouse_is_used_from_every_source(source, sql, expected):
    assert outcome(source, "clickhouse", sql) == expected


@pytest.mark.parametrize("source", ["duckdb", "snowflake", "clickhouse"])
@pytest.mark.parametrize("target", ["postgres", "trino"])
def test_a_division_keeps_its_decimals(source, target):
    assert "CAST(A AS DOUBLE" in outcome(source, target, "a / b").upper()


@pytest.mark.parametrize("source", ["postgres", "trino"])
@pytest.mark.parametrize("target", ["duckdb", "snowflake", "clickhouse"])
def test_a_division_that_may_drop_decimals_is_left_to_a_human(source, target):
    assert outcome(source, target, "a / b") == "manual"
    assert outcome(source, target, "a / 2.0") == "a / 2.0"


@pytest.mark.parametrize(("source", "target"), [("postgres", "trino"), ("trino", "postgres"), ("snowflake", "duckdb")])
def test_a_division_that_does_the_same_is_left_alone(source, target):
    assert outcome(source, target, "a / b") == "a / b"


@pytest.mark.parametrize(
    ("source", "target", "sql"),
    [
        ("trino", "duckdb", "date_diff('day', u, t)"),  # whole units of a TIMESTAMP, not boundaries
        ("trino", "duckdb", "date_trunc('month', d)"),  # a DATE stays a DATE on the source
        ("snowflake", "postgres", "date_trunc('month', d)"),
        ("trino", "duckdb", "date_add('day', 1, d)"),
        ("trino", "postgres", "date_add('month', -1, d)"),
        ("duckdb", "trino", "repeat(s, 2)"),
        ("trino", "duckdb", "date_trunc('quarter', d)"),
        ("trino", "postgres", "date_trunc('week', d)"),
        ("duckdb", "postgres", "date_diff('week', a, b)"),  # which day starts the week
        ("postgres", "trino", "cast(s as decimal)"),  # no decimals there without a scale
        ("postgres", "trino", "a::date - b::date"),  # an interval there
        ("postgres", "trino", "concat(a, b, c, d)"),  # leaves NULLs out, or returns NULL
        ("trino", "duckdb", "d + interval '3' day"),
        ("duckdb", "trino", "d - d2"),
        ("snowflake", "trino", "to_char(d::date, 'yyyy-mm')"),
        ("snowflake", "postgres", "to_char(d::date, 'mon DD')"),
        ("clickhouse", "duckdb", "cast(a / 2 as Nullable(Int64))"),  # truncated, or rounded
        ("duckdb", "snowflake", "j -> '$.a[0]'"),
        ("duckdb", "snowflake", "epoch_ms(t)"),
        ("postgres", "snowflake", "string_to_array(p, ',')"),
        ("trino", "clickhouse", "substr(s, length(s) - 1)"),  # bytes
    ],
)
def test_what_is_known_to_differ_is_reported(source, target, sql):
    assert outcome(source, target, sql) == "manual"


def test_the_emulator_ignores_what_ltrim_removes():
    """So another way of writing it was executed there."""
    assert outcome("duckdb", "snowflake", "ltrim(s, 'H')") == "REGEXP_REPLACE(s, '^[H]+', '')"


@pytest.mark.parametrize("source", ["duckdb", "snowflake", "clickhouse", "trino"])
def test_a_negative_start_is_not_silent_on_postgres(source):
    assert outcome(source, "postgres", "substr(s, -2)") != "substr(s, -2)"


@pytest.mark.parametrize(
    ("source", "target", "sql"),
    [
        ("duckdb", "postgres", "upper(s)"),
        ("trino", "snowflake", "coalesce(a, b)"),
        ("clickhouse", "duckdb", "sum(n)"),
        ("postgres", "trino", "a = 7"),
    ],
)
def test_what_is_the_same_is_not_reported(source, target, sql):
    assert tool(source, target).find(f"select {sql} from t") == []


@pytest.mark.parametrize("sql", ["select a from t where a = 7", "select case when a = 7 then 1 end as r from t"])
def test_a_condition_that_is_not_a_column_is_left_alone(sql):
    assert tool("duckdb", "clickhouse").find(sql) == []


@pytest.mark.parametrize("source", ["bigquery", "postgres", "duckdb"])
@pytest.mark.parametrize("sql", ["(a = 7)", "((a = 7))"])
def test_a_condition_between_parentheses_is_still_a_column(source, sql):
    assert outcome(source, "clickhouse", sql) == sql.replace("a = 7", "toBool(a = 7)")


@pytest.mark.parametrize(
    ("source", "sql"),
    [
        ("duckdb", "array_length(str_split(p, ','))"),
        ("trino", "cardinality(split(p, ','))"),
        ("snowflake", "array_size(split(p, ','))"),
    ],
)
def test_the_length_of_a_split_is_null_for_null_on_clickhouse(source, sql):
    assert outcome(source, "clickhouse", sql).startswith("if(isNull(p), NULL, length(")


def test_no_match_is_null_on_duckdb_too():
    assert outcome("trino", "duckdb", "regexp_extract(s, 'o')") != "REGEXP_EXTRACT(s, 'o')"
    proven = outcome("bigquery", "duckdb", "json_value(j, '$.a')")
    assert outcome("trino", "duckdb", "json_extract_scalar(j, '$.a')") == proven


def test_the_second_item_of_a_split_stays_the_second():
    for target in ("clickhouse", "snowflake"):
        proven = outcome("bigquery", target, "split(p, ',')[safe_offset(1)]")
        assert outcome("trino", target, "element_at(split(p, ','), 2)") in (proven, "manual")


@pytest.mark.parametrize("target", ["duckdb", "postgres", "snowflake", "trino"])
@pytest.mark.parametrize("sql", ["startsWith(s, 'H')", "endsWith(s, 'o')"])
def test_a_test_of_clickhouse_is_0_or_1_as_a_column_only(target, sql):
    assert outcome("clickhouse", target, sql).startswith("CAST(")
    assert "CAST(" not in tool("clickhouse", target).fix(f"select a from t where {sql}")


@pytest.mark.parametrize("target", ["clickhouse", "snowflake", "trino"])
def test_a_half_is_not_a_whole_number(target):
    """`n / 2` drops the decimals on Postgres, `n / 2.0` doesn't."""
    macro = Macro(True, "compile-verified")
    typed = SqlRewriter("postgres", [target], lambda name: macro, False, lambda r: [True] * len(r), types={"n": "int64"})
    assert "INT" not in typed.fix("select round(n / 2.0, 1) as r from t").upper()
    assert "INT" in typed.fix("select n / 2 as r from t").upper()


@pytest.mark.parametrize("types", [{}, {"d": "date"}])
@pytest.mark.parametrize("sql", ["min(d)", "max(d)"])
def test_the_first_date_is_not_a_boolean(types, sql):
    macro = Macro(True, "compile-verified")
    typed = SqlRewriter("snowflake", ["clickhouse"], lambda name: macro, False, lambda r: [True] * len(r), types=types)
    assert "toBool" not in typed.fix(f"select {sql} as r from t")


@pytest.mark.parametrize(("source", "sql"), [("trino", "d + interval '1' day"), ("clickhouse", "d + interval 1 day")])
def test_an_interval_on_an_unknown_type_is_manual_to_snowflake(source, sql):
    assert outcome(source, "snowflake", sql) == "manual"


@pytest.mark.parametrize("sql", ["((d)::date - (d2)::date)", "((cast(t as timestamp))::date - (cast(u as timestamp))::date)"])
def test_days_between_dates_in_parentheses_are_an_interval_on_trino(sql):
    assert outcome("postgres", "trino", sql) == "manual"


def test_every_pair_was_executed_and_none_is_wrong():
    stored = json.loads(PAIRS.read_text(encoding="utf-8"))["pairs"]
    assert set(stored) == {f"{a} -> {b}" for a in run.ENGINES for b in run.TARGETS if a != b}
    assert {(pair, kind): r["wrong"] for pair, kinds in stored.items() for kind, r in kinds.items() if r["wrong"]} == {}


MEASURES = [(f"{a} -> {b}", kind) for a in run.ENGINES for b in run.TARGETS if a != b for kind in ("cases", "natural")]


@pytest.mark.parametrize(("pair", "kind"), MEASURES)
def test_at_least_95_percent_with_types(pair, kind):
    measure = json.loads(PAIRS.read_text(encoding="utf-8"))["pairs"][pair][f"{kind}, types"]
    by_hand = sum(len(measure[outcome]) for outcome in ("manual", "loud", "wrong"))
    assert by_hand <= 0.05 * measure["cases"]


@pytest.mark.parametrize("types", ["types", "no types"])
def test_the_doc_gives_the_rates_measured(types):
    readme = (Path(pairs.__file__).parents[1] / "docs" / "promise-95.md").read_text(encoding="utf-8")
    stored = json.loads(PAIRS.read_text(encoding="utf-8"))["pairs"]
    for source in run.ENGINES:
        cells = []
        for target in sorted(run.ENGINES):
            kinds = stored.get(f"{source} -> {target}", {})
            measures = [kinds[f"{kind}, {types}"] for kind in ("cases", "natural") if kinds]
            left = [(m["cases"], sum(len(m[o]) for o in ("manual", "loud", "wrong"))) for m in measures]
            cells.append(" / ".join(f"{(cases - n) * 1000 // cases / 10:.1f}" for cases, n in left) or "–")
        assert f"| {' | '.join(cells)} |" in readme, source


def _refused_by_the_source(source, kind):
    """Not measured: `left(a, 3)` isn't Trino's, a division by zero isn't Postgres's."""
    refused = {"trino": {"left(s, 3)", "right(s, 2)"}, "postgres": {"n / m::float"}}
    refused["clickhouse"] = {"cast(n as varchar)", "cast(d as varchar)", "current_date is not null", "d < current_date"}
    return refused.get(source, set()) if kind == "natural" else set()


def test_the_stored_pairs_are_about_the_rules_of_today():
    """Fails when a rule changed since: run conformance/pairs.py."""
    stored = json.loads(PAIRS.read_text(encoding="utf-8"))["pairs"]
    macro = Macro(True, "compile-verified")
    for pair, kinds in stored.items():
        source, target = pair.split(" -> ")
        for label, types in pairs.TYPED.items():
            now = SqlRewriter(source, [target], lambda name: macro, False, lambda r: [True] * len(r), types=types)
            # An edge said to be checked is counted as by hand without being manual: only their number is compared.
            assert kinds[f"edges, {label}"]["cases"] == len(pairs.edges(source)), pair
            for kind, queries in {"cases": pairs.originals(source), "natural": pairs.natural(source)}.items():
                measured = kinds[f"{kind}, {label}"]
                refused = _refused_by_the_source(source, kind)
                assert len(queries.keys() - refused) == measured["cases"], (pair, kind)
                manual = {c for c, q in queries.items() if pairs.is_manual(now, q)} - refused
                # What the engine refuses may be reported first. What is right may not: the rate would be wrong.
                assert set(measured["manual"]) <= manual <= {*measured["manual"], *measured["loud"]}, (pair, kind, label)


def test_coexist_keeps_the_source_next_to_the_proven_rule():
    macro = Macro(True, "compile-verified")
    both = SqlRewriter("duckdb", ["clickhouse", "postgres"], lambda name: macro, True, lambda rewrites: [True] * len(rewrites))
    fixed = both.fix("select upper(s) from t")
    assert "upperUTF8(s)" in fixed and "{% if target.type in ['duckdb', 'postgres'] %}upper(s)" in fixed
    assert both.fix(fixed) == fixed


def test_the_text_of_an_object_differs_from_postgres_to_duckdb():
    """`{"b": 1}` keeps its spaces on Postgres."""
    assert outcome("postgres", "duckdb", "j ->> 'k'") == "manual"


@pytest.mark.parametrize("target", ["duckdb", "postgres", "snowflake", "trino"])
def test_a_number_of_seconds_is_not_taken_for_a_timestamp(target):
    """toDateTime64 also reads a number, as seconds: `epoch_ms(n)` gives a TIMESTAMP on DuckDB instead."""
    sql = "toUnixTimestamp64Milli(toDateTime64(t, 3, 'UTC'))"
    macro = Macro(True, "compile-verified")

    def by_hand(types):
        typed = SqlRewriter("clickhouse", [target], lambda name: macro, False, lambda r: [True] * len(r), types=types)
        return any("manual" in match.support for match in typed.find(f"select {sql} as r from x"))

    assert by_hand({}) and by_hand({"t": "int64"}) and not by_hand({"t": "timestamp"})


def test_the_readme_promises_what_is_proven():
    """The 25 pairs above, and the five targets of `test_at_least_95_percent_is_automatic`."""
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    pairs_measured = json.loads(PAIRS.read_text(encoding="utf-8"))["pairs"]
    assert len(pairs_measured) + len(run.ENGINES) == 30 and "In 30 directions, at least 95 %" in readme
