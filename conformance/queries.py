"""Runs `queries.yml` on each source that has QUALIFY, then its rewrite on each target that doesn't (`migrate`), and
the single text of `coexist` on every dialect, the source included.

    python conformance/queries.py [source ...] [--bigquery]

Development only. BigQuery's rows are kept in `expected_queries.json`; `--bigquery` runs it again, and reads no
table. Without them, nothing is stored for BigQuery, so its QUALIFY stays with a human. The text of `coexist` only
runs on BigQuery with `--bigquery`: until then, a run with BigQuery in it is reported.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from typing import Any

import jinja2
import run
import yaml

from dbt_portable.evidence import NATIVE, Verdict
from dbt_portable.qualify import EVERYWHERE_PATH, QUERIES_PATH, READS_THE_ALIAS
from dbt_portable.sql_rewriter import Macro, SqlRewriter

CASES = yaml.safe_load((run.HERE / "queries.yml").read_text(encoding="utf-8"))
#: What `coexist` is measured on.
EVERYWHERE = [*CASES["rewritten"], *CASES["everywhere"]]
EXPECTED = run.HERE / "expected_queries.json"
ALIASES = run.HERE / "evidence_aliases.json"
SOURCES = ("bigquery", "clickhouse", "duckdb", "snowflake")
TARGETS = ("postgres", "trino")


@cache
def connect(dialect: str) -> tuple[run.Run, str]:
    """Once each: the emulator of Snowflake can't be opened twice."""
    return run._bigquery() if dialect == "bigquery" else run.ENGINES[dialect]()


def rows(engine: run.Run, sql: str) -> list | str:
    """Without their order: the queries don't give any."""
    try:
        return sorted(([run.plain(v) for v in row] for row in engine(sql)), key=lambda r: [(v is None, str(v)) for v in r])
    except Exception as e:  # noqa: BLE001 - every driver has its own
        if run.plain(engine("select 1 as one")[0][-1]) != 1:
            raise RuntimeError("the engine no longer answers") from e
        return "error: " + " ".join(str(e).split())[:200]


def statement(dialect: str, query: str) -> str:
    """The query on the rows of cases.yml. It may start with its own CTE."""
    table = run.table(dialect)
    return table.rstrip() + ", " + query.removeprefix("with ") if query.startswith("with ") else table + query


def expected(source: str) -> dict[str, list] | None:
    """The rows of the queries of both modes. BigQuery's may lack those of `coexist`."""
    if source == "bigquery" and "--bigquery" not in sys.argv:
        return json.loads(EXPECTED.read_text(encoding="utf-8"))["queries"] if EXPECTED.exists() else None
    engine, version = connect(source)
    found = {query: rows(engine, statement(source, query)) for query in EVERYWHERE}
    refused = [f"{query}: {result}" for query, result in found.items() if isinstance(result, str)]
    if refused:
        sys.exit(f"{source} refuses {len(refused)} queries, nothing stored. The first: {refused[0]}")
    if source == "bigquery":
        document = {"engine": version, "date": dt.date.today().isoformat(), "queries": found}
        EXPECTED.write_text(json.dumps(document, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return found  # type: ignore[return-value]


def rewriter(source: str, *targets: str, coexist: bool = False) -> SqlRewriter:
    """The tool, as if these queries were already proven: that is what is measured."""
    return SqlRewriter(
        source,
        targets,
        lambda name: Macro(True, "compile-verified"),
        coexist=coexist,
        rewrite_qualify=coexist,
        compile_check=lambda rewrites: [True] * len(rewrites),
        only_executed=False,
        queries=lambda source, target: Verdict(NATIVE, "run-verified"),
    )


def assess(target: str, wanted: dict[str, dict[str, list]]) -> dict[str, dict[str, Any]]:
    engine, version = connect(target)
    results = {}
    for source, queries in wanted.items():
        tool = rewriter(source, target)
        different = {}
        for query in CASES["rewritten"]:
            written = tool.fix(query)
            got = rows(engine, statement(target, written))
            if not equal(got, queries[query]):
                different[query] = {"sql": written, "got": got, "want": queries[query]}
        kept = [query for query in CASES["reported"] if not any("manual" in m.support for m in tool.find(query))]
        if kept:
            sys.exit(f"{source} to {target}: rewritten, and should be reported: {kept[0]}")
        results[source] = {
            "engine": version,
            "date": dt.date.today().isoformat(),
            "emulator": source == "snowflake",
            "cases": CASES["rewritten"],
            "different": different,
        }
    return results


def equal(got: list | str, want: list) -> bool:
    if not isinstance(got, list) or len(got) != len(want):
        return False
    return all(run.same(a, b) for x, y in zip(got, want, strict=True) for a, b in zip(x, y, strict=True))


def everywhere(dialect: str, texts: dict[str, dict[str, str]], wanted: dict[str, dict[str, list]]) -> dict[str, dict]:
    """What `coexist` wrote once per source, run on `dialect`."""
    engine, version = connect(dialect)
    results = {}
    for source, written in texts.items():
        if dialect == "bigquery" != source:
            continue
        different = {}
        for query, text in written.items():
            sql = jinja2.Template(text).render(target={"type": dialect})
            got = rows(engine, statement(dialect, sql))
            if not equal(got, wanted[source][query]):
                different[query] = {"sql": sql, "got": got, "want": wanted[source][query]}
        results[source] = {
            "engine": version,
            "date": dt.date.today().isoformat(),
            "emulator": "snowflake" in (source, dialect),
            "cases": list(written),
            "different": different,
        }
    return results


def coexist(wanted: dict[str, dict[str, list]]) -> int:
    complete = {source: queries for source, queries in wanted.items() if set(EVERYWHERE) <= set(queries)}
    if "--bigquery" not in sys.argv and complete.pop("bigquery", None):  # the source runs the new text too
        wanted = {source: queries for source, queries in wanted.items() if source != "bigquery"}
        print("coexist bigquery: needs --bigquery, what is stored is kept")
    # Towards BigQuery, the order of NULLs was never executed: it is only measured as a source.
    dialects = [*run.ENGINES, *(["bigquery"] if "bigquery" in complete and "--bigquery" in sys.argv else [])]
    texts = {}
    for source in complete:
        tool = rewriter(source, *(d for d in run.ENGINES if d != source), coexist=True)
        written = {query: tool.fix(query) for query in EVERYWHERE}
        left = {query for query, text in written.items() if "qualify" in text.lower()}
        if left != (set() if source in READS_THE_ALIAS else set(CASES["filters_on_an_alias"])):
            sys.exit(f"{source}, coexist: not the queries expected by hand: {sorted(left)}")
        texts[source] = {query: text for query, text in written.items() if query not in left}
    with ThreadPoolExecutor(len(dialects)) as pool:
        found = dict(zip(dialects, pool.map(lambda d: everywhere(d, texts, complete), dialects), strict=True))
    stored = json.loads(EVERYWHERE_PATH.read_text(encoding="utf-8")) if EVERYWHERE_PATH.exists() else {}
    failed = 0
    for source in complete:
        stored[source] = {dialect: found[dialect][source] for dialect in dialects if source in found[dialect]}
        for dialect, result in stored[source].items():
            failed += len(result["different"])
            print(f"coexist {source}, on {dialect}: {len(result['cases'])} queries, {len(result['different'])} different")
            for query, why in result["different"].items():
                print(f"   {query}\n      {why['sql']}\n      got  {why['got']}\n      want {why['want']}")
    EVERYWHERE_PATH.write_text(json.dumps(stored, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    for source in set(wanted) - set(complete):
        print(f"coexist {source}: rows missing, nothing stored")
    return failed


def aliases() -> int:
    """From each source to ClickHouse. BigQuery's rows come from `--bigquery`, and are kept."""
    stored = json.loads(ALIASES.read_text(encoding="utf-8")) if ALIASES.exists() else {}
    failed = 0
    for source in ("bigquery", *(d for d in run.ENGINES if d != "clickhouse")):
        engine, version = connect("clickhouse")
        kept = stored.get(source, {}).get("expected", {}) if source == "bigquery" and "--bigquery" not in sys.argv else None
        if kept is not None and set(kept) != set(CASES["aliases"]):
            print(f"aliases {source}: rows missing, nothing stored")
            continue
        ask = connect(source)[0] if kept is None else None
        tool, different, wanted = rewriter(source, "clickhouse"), {}, {}
        for query in CASES["aliases"]:
            wanted[query] = want = rows(ask, statement(source, query)) if ask else kept[query]  # type: ignore[index]
            if isinstance(want, str):
                sys.exit(f"{source} refuses {query}: {want}")
            written = tool.fix(query)
            got = rows(engine, statement("clickhouse", written))
            if not equal(got, want):
                different[query] = {"sql": written, "got": got, "want": want}
        failed += len(different)
        print(f"aliases {source} -> clickhouse: {len(wanted)} queries, {len(different)} different")
        for query, why in different.items():
            print(f"   {query}\n      {why['sql']}\n      got  {why['got']}\n      want {why['want']}")
        stored[source] = {"engine": version, "date": dt.date.today().isoformat(), "expected": wanted, "different": different}
    ALIASES.write_text(json.dumps(stored, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    return failed


def main() -> int:
    sources = [a for a in sys.argv[1:] if not a.startswith("--")] or list(SOURCES)
    wanted = {source: found for source in sources if (found := expected(source)) is not None}
    with ThreadPoolExecutor(len(TARGETS)) as pool:
        results = dict(zip(TARGETS, pool.map(lambda target: assess(target, wanted), TARGETS), strict=True))
    stored = json.loads(QUERIES_PATH.read_text(encoding="utf-8")) if QUERIES_PATH.exists() else {}
    failed = 0
    for source in wanted:
        stored[source] = {target: results[target][source] for target in TARGETS}
        for target, result in stored[source].items():
            failed += len(result["different"])
            print(f"{source} -> {target}: {len(result['cases'])} queries, {len(result['different'])} different")
            for query, why in result["different"].items():
                print(f"   {query}\n      {why['sql']}\n      got  {why['got']}\n      want {why['want']}")
    QUERIES_PATH.write_text(json.dumps(stored, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    for source in set(sources) - set(wanted):
        print(f"{source}: no expected rows, nothing stored")
    failed += coexist(wanted) + aliases()
    return int(failed > 0)


if __name__ == "__main__":
    sys.exit(main())
