"""The stored evidence still describes what the tool writes, and DuckDB still returns
BigQuery's values. The other engines run with `python conformance/run.py`."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "conformance"))

import equivalents
import run

from dbt_portable import evidence
from dbt_portable.constants import CONFIDENCE_EMULATOR, CONFIDENCE_RUN
from dbt_portable.probe_base import Probe
from dbt_portable.sql_rewriter import Macro, SqlRewriter

WANTED = run.expected(refresh=False)
STORED = evidence._bundled()
QUERIES = run.statements()

#: What a human has to do, for each target. A change here is a decision, not an accident.
BY_HAND = {
    "clickhouse": {
        "array_agg(s order by n desc, id limit 1)[offset(0)]",
        "cume_dist() over (order by g)",
        "(select max(v) from unnest(split(p, ',')) as v)",
        "cast(t as time)",
        "json_extract(j, '$.a')",
        "json_query('{\"a\": 1.50}', '$.a')",
        "json_query('{\"a\": null}', '$.a')",
        "json_query(j, '$.a')",
        "parse_time('%H:%M:%S', substr(moment, 12))",
        "safe_cast(q as time)",
        "time(t)",
        "time_add(cast(t as time), interval 1 hour)",
        "time_trunc(cast(t as time), hour)",
        "to_json_string(parse_json(j))",
    },
    "duckdb": {
        "cast(n as bignumeric)",
        "json_extract(j, '$.a')",
        "json_query('{\"a\": 1.50}', '$.a')",
        "json_query('{\"a\": null}', '$.a')",
        "json_query(j, '$.a')",
        "json_value_array(j, '$.a')",
        "safe_cast(q as time)",
        "to_json_string(parse_json(j))",
    },
    "postgres": {
        "json_extract(j, '$.a')",
        "json_query('{\"a\": 1.50}', '$.a')",
        "json_query('{\"a\": null}', '$.a')",
        "json_query(j, '$.a')",
        "json_value_array(j, '$.a')",
        "last_value(n ignore nulls) over (order by id rows between unbounded preceding and current row)",
        "safe_cast(q as time)",
        "to_json_string(parse_json(j))",
    },
    "snowflake": {
        "array_agg(s order by n desc, id limit 1)[offset(0)]",
        "(select max(v) from unnest(split(p, ',')) as v)",
        "array_agg(s ignore nulls order by id)",
        "cast(n as bignumeric)",
        "json_extract(j, '$.a')",
        "json_query('{\"a\": 1.50}', '$.a')",
        "json_query('{\"a\": null}', '$.a')",
        "json_query(j, '$.a')",
        "json_value_array(j, '$.a')",
        # The emulator only reads `"T"` in a format, no other text.
        "parse_date('Day %Y%m%d', concat('Day ', ymd))",
        "parse_timestamp('%Y-%m-%dT%H:%M:%SZ', concat(replace(moment, ' ', 'T'), 'Z'))",
        "safe_cast(q as datetime)",
        "safe_cast(q as time)",
        "safe_cast(q as timestamp)",
        "to_json_string(parse_json(j))",
    },
    "trino": {
        "approx_quantiles(id, 4)[offset(1)]",
        "approx_quantiles(n, 10)[offset(9)]",
        "approx_quantiles(n, 2)[offset(1)]",
        "cast(n as bignumeric)",
        "json_extract(j, '$.a')",
        "json_query('{\"a\": 1.50}', '$.a')",
        "json_query('{\"a\": null}', '$.a')",
        "json_query(j, '$.a')",
        "json_value_array(j, '$.a')",
        "repeat(s, 2)",
        "to_json_string(parse_json(j))",
    },
}


def tool(target, coexist=False):
    macro = Macro(True, "compile-verified")
    return SqlRewriter("bigquery", [target], lambda name: macro, coexist, lambda rewrites: [True] * len(rewrites))


def test_every_case_was_executed_everywhere():
    assert set(WANTED) == set(QUERIES) and all(isinstance(result, list) for result in WANTED.values())
    checked = set(QUERIES) - set(run.CASES["caveats"])
    for target in run.ENGINES:
        assert {run.key_of(case) for case in checked} == set(STORED[target]["functions"])
        proven = {case for f in STORED[target]["functions"].values() if f["step"] for case in f["cases"]}
        assert checked - proven == BY_HAND[target]


def _rate(target: str) -> tuple[int, int]:
    functions = STORED[target]["functions"].values()
    return sum(bool(f["step"]) for f in functions), len(functions)


@pytest.mark.parametrize("target", run.ENGINES)
def test_at_least_95_percent_is_automatic(target):
    proven, functions = _rate(target)
    assert functions >= 215, "a function left the list"
    assert proven / functions >= 0.95


def test_the_doc_gives_the_rates_of_the_evidence():
    readme = (Path(__file__).parents[1] / "docs" / "promise-95.md").read_text(encoding="utf-8")
    for target in run.ENGINES:
        proven, functions = _rate(target)
        assert f"| {STORED[target]['engine']}" in readme and f"| {proven} of {functions} |" in readme, target


@pytest.mark.parametrize("target", run.ENGINES)
def test_evidence_is_about_the_sql_written_today(target):
    """Fails when a rule changed since its cases were executed: run conformance/run.py."""
    rewriter = tool(target)
    for function in STORED[target]["functions"].values():
        if function["step"] not in (evidence.SQLGLOT, evidence.NATIVE):
            continue  # a macro takes dbt to be rendered
        for case, executed in function["cases"].items():
            written = rewriter.fix(QUERIES[case])
            if "{{" not in written:  # a macro inside
                expression = written.split(" as r from src")[0]
                # `length(s)` is left as it is where LENGTH(s) was executed for `char_length(s)`.
                left_alone = written == QUERIES[case] and expression.upper().endswith(executed.upper())
                assert expression.endswith(executed) or left_alone, case


def test_duckdb_returns_the_values_of_bigquery():
    pytest.importorskip("duckdb")
    engine, _ = run.ENGINES["duckdb"]()
    for function in STORED["duckdb"]["functions"].values():
        for case, sql in function.get("cases", {}).items():
            head = QUERIES[case].split(", ", 1)[0]
            tail = QUERIES[case].split(" as r from src", 1)[1]
            got = run.execute(engine, f"{run.table('duckdb')}{head}, {sql} as r from src{tail}")
            assert isinstance(got, list) and all(map(run.same, got, WANTED[case])), (case, got)


def test_what_differs_silently_is_reported():
    """ClickHouse has `length`, but it counts bytes."""
    (match,) = tool("clickhouse").find("select length(s) from t")
    assert match.macro == "lengthUTF8(s)" and match.confidence == CONFIDENCE_RUN
    assert tool("postgres").find("select length(s), coalesce(a, b) from t") == []


def test_an_emulator_is_not_the_warehouse():
    (match,) = tool("snowflake").find("select string_agg(s, '|' order by id) from t")
    assert match.confidence == CONFIDENCE_EMULATOR


@pytest.mark.parametrize("target", run.ENGINES)
@pytest.mark.parametrize(
    "sql",
    [
        "string_agg(distinct a, ',' limit 2)",
        "date_trunc(d, week(friday))",
        "farm_fingerprint(a)",
        "net.host(a)",
        "my_udf(a)",
    ],
)
def test_what_was_never_executed_stays_with_a_human(target, sql):
    query = f"select {sql} from t"
    assert tool(target).fix(query) == query
    found = tool(target).find(query)
    assert found and all("manual rewrite" in m.support and "dbt." not in m.macro for m in found)


def test_one_macro_that_refuses_does_not_take_the_others_down(monkeypatch):
    from dbt_portable import compile_check

    def _compile(config, name, content, dialect, error_label):
        if "bad" in content:
            raise RuntimeError("Unsupported datepart")
        return Probe(content.replace("{{ ", "").replace(" }}", ""))

    monkeypatch.setattr(compile_check, "compile_probe", _compile)
    assert compile_check.render_calls(None, ["a()", "bad()", "c()"], "postgres") == ["a()", None, "c()"]


@pytest.mark.parametrize("target", run.ENGINES)
@pytest.mark.parametrize("name", ["datetime(a)", "unix_millis(a)", "time_trunc(a, hour)", "time_diff(a, b, minute)"])
def test_a_name_only_bigquery_has_is_always_reported(target, name):
    """Snowflake's emulator accepts them: having run there proves nothing."""
    assert tool(target).find(f"select {name} from t")


def test_a_condition_is_a_bool_on_clickhouse():
    query = "select a = b as same, a in (1, 2) as listed, c, d as other from t where a = b"
    assert tool("clickhouse").fix(query) == (
        "select toBool(a = b) as same, toBool(a IN (1, 2)) as listed, c, d as other from t where a = b"
    )
    assert tool("postgres").find(query) == []


def test_a_division_of_integers_keeps_its_decimals():
    assert tool("trino").fix("select a / b / c as r from t") == "select (CAST(a AS DOUBLE) / b) / c as r from t"
    assert tool("trino").fix("select sum(a) / count(*) as r from t") == "select (CAST(sum(a) AS DOUBLE) / count(*)) as r from t"
    assert tool("duckdb").find("select a / b from t") == []


def test_an_outage_is_not_evidence():
    def _down(sql):
        raise ConnectionError("gone")

    with pytest.raises(ConnectionError):
        run.execute(_down, "select 1")


def test_a_lack_of_memory_is_not_evidence(monkeypatch):
    """ClickHouse refuses a query, then takes it a second later."""
    monkeypatch.setattr(run.time, "sleep", lambda seconds: None)
    refusals = ["Code: 241. DB::Exception: (total) memory limit exceeded"] * 2

    def _short(sql):
        if refusals and sql != "select 1 as one":
            raise RuntimeError(refusals.pop())
        return [(1,)]

    assert run.execute(_short, "select sum(n)") == [1]
    refusals.extend(["memory limit exceeded"] * 99)
    with pytest.raises(RuntimeError, match="memory"):
        run.execute(_short, "select sum(n)")


def test_the_report_names_the_engine_the_caveat_and_the_failure(tmp_path):
    from dbt_portable import audit
    from dbt_portable.findings import Finding

    def _report(target, sql):
        (m,) = tool(target).find(sql)
        path = tmp_path / "models/a.sql"
        finding = Finding(path, m.line, m.kind, m.snippet, m.macro, m.support, m.confidence, evidence=m.evidence)
        return audit.build(
            command="migrate", project_dir=tmp_path, source="bigquery", targets=[target], files=[], findings=[finding], changes=[]
        )

    report = _report("trino", "select approx_quantiles(n, 2)[offset(1)] from t")
    assert "APPROX_PERCENTILE(" in report["findings"][0]["why_manual"] and report["findings"][0]["evidence"] == []
    report = _report("postgres", "select string_agg(s, '|' order by id) from t")
    assert report["findings"][0]["evidence"][0]["engine"].startswith("PostgreSQL")
    caveated = [
        (target, case)
        for target in run.ENGINES
        for f in STORED[target]["functions"].values()
        if "caveat" in f and f["step"] != evidence.UNCHANGED
        for case in f["cases"]
        if len(tool(target).find(QUERIES[case])) == 1
    ]
    assert caveated
    for target, case in caveated:
        report = _report(target, QUERIES[case])
        assert report["findings"][0]["evidence"][0]["caveat"]
        assert "## Rewritten, but to check" in audit.to_markdown(report)


@pytest.mark.parametrize("target", run.ENGINES)
@pytest.mark.parametrize(
    "sql",
    [
        "format_time('%I:%M %p', cast(t as time))",  # another shape than the one executed
        "time_trunc(cast(t as time), millisecond)",
        "array_to_string(split(p, sep), '|')",
        "array_to_string(split(p, ','), '|', 'none')",
        "ltrim(s, '^-')",
    ],
)
def test_a_shape_that_was_not_executed_gets_none_of_the_new_rules(target, sql):
    written = tool(target).fix(f"select {sql} as r from t").lower()
    assert not re.search(r"replace\(|'2000-01-01'|time_from_parts|timestamp\), ", written), written


def test_a_time_that_comes_out_stays_manual_on_clickhouse():
    found = tool("clickhouse").find("select format_time('%H:%M', a) as r, cast(t as time) as c from t")
    assert len(found) == 2 and all("manual" in m.support for m in found)


FUEL = sorted((Path(__file__).parents[1] / "examples" / "fuel").glob("[mt]*/**/*.sql"))


@pytest.mark.parametrize("target", run.ENGINES)
def test_at_least_95_percent_on_a_whole_project(target):
    """`examples/fuel`, written in BigQuery, with `migrate`: what the README promises."""
    rewriter, total, by_hand = tool(target), 0, 0
    for path in FUEL:
        text = path.read_text(encoding="utf-8")
        total += rewriter.expressions(text)
        by_hand += sum("manual" in m.support for m in rewriter.find(text))
    assert total > 100 and (total - by_hand) / total >= 0.95, (by_hand, total)


def test_what_needs_nothing_is_an_expression_too():
    query = "select sum(a) as s, to_json_string(b) as j, c from t group by c"
    assert tool("postgres").expressions(query) == 2
    assert tool("postgres").expressions("select a from t") == 0


def test_a_bigquery_proof_stays_with_its_own_entry():
    """Two entries can write BigQuery alike and mean something else: only the first one ran there."""
    written = ["unix_micros(t) / 1000000"]
    before = [{"duckdb": ["epoch(t)"], "bigquery": written}]
    assert equivalents.carried(written, {"duckdb": ["epoch(t)"]}, None, before) == {"bigquery": written}
    assert equivalents.carried(written, {"trino": ["to_unixtime(t)"]}, None, before) == {}
