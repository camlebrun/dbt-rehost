"""Runs `queries.yml` on each source that has QUALIFY, then its rewrite on each target that doesn't.

    python conformance/queries.py [source ...] [--bigquery]

Development only. BigQuery's rows are kept in `expected_queries.json`; `--bigquery` runs it again, and reads no
table. Without them, nothing is stored for BigQuery, so its QUALIFY stays with a human.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import run
import yaml

from dbt_portable.evidence import NATIVE, Verdict
from dbt_portable.qualify import QUERIES_PATH
from dbt_portable.sql_rewriter import Macro, SqlRewriter

CASES = yaml.safe_load((run.HERE / "queries.yml").read_text(encoding="utf-8"))
EXPECTED = run.HERE / "expected_queries.json"
SOURCES = ("bigquery", "clickhouse", "duckdb", "snowflake")
TARGETS = ("postgres", "trino")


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
    if source == "bigquery" and "--bigquery" not in sys.argv:
        return json.loads(EXPECTED.read_text(encoding="utf-8"))["queries"] if EXPECTED.exists() else None
    engine, version = run._bigquery() if source == "bigquery" else run.ENGINES[source]()
    found = {query: rows(engine, statement(source, query)) for query in CASES["rewritten"]}
    refused = [f"{query}: {result}" for query, result in found.items() if isinstance(result, str)]
    if refused:
        sys.exit(f"{source} refuses {len(refused)} queries, nothing stored. The first: {refused[0]}")
    if source == "bigquery":
        document = {"engine": version, "date": dt.date.today().isoformat(), "queries": found}
        EXPECTED.write_text(json.dumps(document, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return found  # type: ignore[return-value]


def rewriter(source: str, target: str) -> SqlRewriter:
    """The tool, as if these queries were already proven: that is what is measured."""
    return SqlRewriter(
        source,
        [target],
        lambda name: Macro(True, "compile-verified"),
        coexist=False,
        compile_check=lambda rewrites: [True] * len(rewrites),
        only_executed=False,
        queries=lambda source, target: Verdict(NATIVE, "run-verified"),
    )


def assess(target: str, wanted: dict[str, dict[str, list]]) -> dict[str, dict[str, Any]]:
    engine, version = run.ENGINES[target]()
    results = {}
    for source, queries in wanted.items():
        tool = rewriter(source, target)
        different = {}
        for query, want in queries.items():
            written = tool.fix(query)
            got = rows(engine, statement(target, written))
            equal = isinstance(got, list) and len(got) == len(want)
            if not equal or not all(run.same(a, b) for x, y in zip(got, want, strict=True) for a, b in zip(x, y, strict=True)):
                different[query] = {"sql": written, "got": got, "want": want}
        kept = [query for query in CASES["reported"] if not any("manual" in m.support for m in tool.find(query))]
        if kept:
            sys.exit(f"{source} to {target}: rewritten, and should be reported: {kept[0]}")
        results[source] = {
            "engine": version,
            "date": dt.date.today().isoformat(),
            "emulator": source == "snowflake",
            "cases": list(queries),
            "different": different,
        }
    return results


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
    return int(failed > 0)


if __name__ == "__main__":
    sys.exit(main())
