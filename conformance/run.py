"""Runs `cases.yml` on BigQuery, then on every target after conversion, and records which way
of writing each function returns the same values.

    python conformance/run.py [target ...] [--bigquery]

Development only. See CONTRIBUTING.md for the engines it needs. BigQuery reads no table; its
results are kept in `expected.json`, and `--bigquery` runs it again.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import sys
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from dbt_portable import evidence as ev
from dbt_portable.compile_check import compile_check, render_calls
from dbt_portable.constants import CONFIDENCE_RUN
from dbt_portable.project import load_project_config
from dbt_portable.sql_detector import SqlDetector, parse
from dbt_portable.sql_rewriter import NULLS_ORDER, Macro, SqlRewriter

HERE = Path(__file__).parent
EXPECTED = HERE / "expected.json"
CASES = yaml.safe_load((HERE / "cases.yml").read_text(encoding="utf-8"))

#: Not UTC: a rewrite that reads the time zone of the session would look right otherwise.
SESSION = "Europe/Paris"

_NOWHERE = {"host": "127.0.0.1", "port": 1, "user": "x", "schema": "x"}
OUTPUTS: dict[str, dict] = {  # to render the macros: nothing connects
    "bigquery": {"method": "oauth-secrets", "token": "fake", "project": "x", "dataset": "x"},
    "clickhouse": {**_NOWHERE, "password": "x"},
    "duckdb": {"path": ":memory:"},
    "postgres": {**_NOWHERE, "password": "x", "dbname": "x"},
    "snowflake": {"account": "fake", "user": "x", "password": "x", "database": "x", "warehouse": "x", "schema": "x"},
    "trino": {**_NOWHERE, "method": "none", "database": "x"},
}
# What `dbt-portable` turns each column type into.
TYPES: dict[str, dict[str, str]] = {
    "bigquery": {t: t for t in ("int64", "string", "float64", "numeric", "bool", "date", "timestamp")},
    "duckdb": {"int64": "bigint", "string": "varchar", "float64": "double", "numeric": "decimal(28,6)"},
    "snowflake": {"int64": "bigint", "string": "varchar", "float64": "double", "numeric": "numeric(28,6)", "bool": "boolean"},
    "postgres": {"int64": "bigint", "string": "text", "float64": "double precision", "numeric": "numeric(28,6)"},
    "trino": {
        "int64": "bigint",
        "string": "varchar",
        "float64": "double",
        "numeric": "decimal(28,6)",
        "timestamp": "timestamp(6)",
    },
    "clickhouse": {
        "int64": "Nullable(Int64)",
        "string": "Nullable(String)",
        "float64": "Nullable(Float64)",
        "numeric": "Nullable(Decimal(28,6))",
        "bool": "Nullable(Bool)",
        "date": "Nullable(Date32)",
        "timestamp": "Nullable(DateTime64(6, 'UTC'))",
    },
}

Run = Callable[[str], list[tuple]]


# -- engines -----------------------------------------------------------------------


def _naive(value: Any) -> Any:
    return value.replace(tzinfo=None) if isinstance(value, dt.datetime) else value


def _bigquery() -> tuple[Run, str]:
    from google.cloud import bigquery

    client = bigquery.Client(project=os.environ["CONFORMANCE_BQ_PROJECT"], location="EU")
    config = bigquery.QueryJobConfig(maximum_bytes_billed=100_000_000)
    # BigQuery's TIMESTAMP becomes a type without time zone everywhere, holding UTC.
    return lambda sql: [tuple(map(_naive, r)) for r in client.query(sql, config).result()], "BigQuery"


def _duckdb() -> tuple[Run, str]:
    import duckdb

    con = duckdb.connect()
    con.execute(f"set timezone = '{SESSION}'")
    return lambda sql: con.execute(sql).fetchall(), f"DuckDB {duckdb.__version__}"


def _snowflake() -> tuple[Run, str]:
    from importlib.metadata import version

    import fakesnow
    import snowflake.connector

    patch = fakesnow.patch()
    patch.__enter__()
    _KEPT.append(patch)  # collected, it would close the connection
    con = snowflake.connector.connect(database="db", schema="s")
    return lambda sql: con.cursor().execute(sql).fetchall(), f"fakesnow {version('fakesnow')} (emulator)"


def _postgres() -> tuple[Run, str]:
    import psycopg2

    con = psycopg2.connect(host="127.0.0.1", port=55432, user="postgres", password=os.environ.get("CONFORMANCE_PASSWORD", "pw"))
    con.autocommit = True
    cursor = con.cursor()
    cursor.execute(f"set timezone = '{SESSION}'")

    def _run(sql: str) -> list[tuple]:
        cursor.execute(sql)
        return cursor.fetchall()

    return _run, "PostgreSQL " + _run("show server_version")[0][0]


def _trino() -> tuple[Run, str]:
    import trino

    con = trino.dbapi.connect(
        host="127.0.0.1", port=58080, user="conformance", catalog="iceberg", schema="shop", timezone=SESSION
    )

    def _run(sql: str) -> list[tuple]:
        cursor = con.cursor()
        cursor.execute(sql)
        return [tuple(r) for r in cursor.fetchall()]

    return _run, f"Trino {_run('select version()')[0][0]} (Iceberg)"


def _clickhouse() -> tuple[Run, str]:
    import clickhouse_connect

    client = clickhouse_connect.get_client(
        host="127.0.0.1", port=58123, password=os.environ.get("CONFORMANCE_PASSWORD", "pw"), autogenerate_session_id=False
    )
    return lambda sql: [tuple(map(_naive, r)) for r in client.query(sql).result_rows], f"ClickHouse {client.server_version}"


_KEPT: list[Any] = []
ENGINES = {
    "duckdb": _duckdb,
    "snowflake": _snowflake,
    "postgres": _postgres,
    "trino": _trino,
    "clickhouse": _clickhouse,
}
#: BigQuery is a target too, named on the command line: it queries a real project.
TARGETS = {**ENGINES, "bigquery": _bigquery}


# -- cases -------------------------------------------------------------------------


def _sixty_years_before(value: Any) -> str:
    return re.sub(r"^\d{4}", lambda year: str(int(year[0]) - 60), str(value))


def table(dialect: str, old: bool = False) -> str:
    """The rows of cases.yml as a CTE, typed for `dialect`. `old`: with every date before 1970."""
    types = TYPES[dialect]
    selects = []
    for row in CASES["rows"]:
        cells = []
        for (name, kind), value in zip(CASES["columns"].items(), row, strict=True):
            text = str(value).lower() if kind == "bool" else str(value)
            if old and kind in ("date", "timestamp"):
                text = _sixty_years_before(value)
            quoted = text.replace("'", "\\'" if dialect == "bigquery" else "''")
            literal = "null" if value is None else f"'{quoted}'"
            cells.append(f"cast({literal} as {types.get(kind, 'boolean' if kind == 'bool' else kind)}) as {name}")
        selects.append("select " + ", ".join(cells))
    return "with src as (\n" + "\nunion all\n".join(selects) + "\n)\n"


def statements() -> dict[str, str]:
    """BigQuery expression -> its query, without the CTE."""
    queries = {}
    for kind in ("scalar", "window", "order"):
        for e in CASES[kind]:
            queries[e] = f"select id, {e} as r from src order by id"
    for e in CASES["caveats"]:
        queries[e] = f"select id, {e} as r from src order by id"
    for e in CASES["aggregate"]:
        queries[e] = f"select g, {e} as r from src group by g order by g"
    return queries


def plain(value: Any) -> Any:
    """A value that can be compared and stored. Dates and times stay distinct types."""
    if isinstance(value, bool) or value is None or isinstance(value, (int, str)):
        return value
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, float):
        return None if math.isnan(value) else int(value) if value.is_integer() else round(value, 9)
    if isinstance(value, dt.datetime):
        zoned = "tz" if value.tzinfo else ""
        value = value.astimezone(dt.timezone.utc).replace(tzinfo=None) if value.tzinfo else value
        return f"timestamp{zoned} {value.isoformat()}"
    if isinstance(value, dt.date):
        return "date " + value.isoformat()
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return f"{type(value).__name__} {value!r}"


def same(a: Any, b: Any) -> bool:
    if (a is None and b == []) or (a == [] and b is None):
        return True  # BigQuery's driver returns a NULL array as an empty one
    if isinstance(a, str) and isinstance(b, list) and a.startswith("["):
        return json.loads(a) == b  # Snowflake's driver returns an array as text
    if type(a) is bool or type(b) is bool:
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-6)
    return type(a) is type(b) and a == b


def execute(run: Run, sql: str, tries: int = 8) -> list | str:
    try:
        return [plain(r[-1]) for r in run(sql)]
    except Exception as e:  # noqa: BLE001 - every driver has its own
        if "memory limit exceeded" in str(e):  # ClickHouse: it says nothing of the SQL
            if tries == 1:
                raise RuntimeError("the engine has no memory left: restart it") from e
            time.sleep(2)
            return execute(run, sql, tries - 1)
        # The engine refused this SQL, or is it down? An outage must not be stored as evidence.
        if plain(run("select 1 as one")[0][-1]) != 1:
            raise RuntimeError("the engine no longer answers") from e
        return "error: " + " ".join(str(e).split())[:200]


_READS_A_DATE = re.compile(r"\b(?:d|d2|t|u)\b")


def dated() -> dict[str, str]:
    """The queries to run again before 1970: some types start there."""
    cases = [*CASES["scalar"], *CASES["window"]]
    return {c: q for c, q in statements().items() if c in cases and _READS_A_DATE.search(re.sub("'[^']*'", "", c))}


def before_1970() -> dict[str, list]:
    return json.loads(EXPECTED.read_text(encoding="utf-8"))["before_1970"]


def expected(refresh: bool) -> dict[str, list]:
    if EXPECTED.exists() and not refresh:
        return json.loads(EXPECTED.read_text(encoding="utf-8"))["cases"]
    run, engine = _bigquery()
    queries = statements()
    with ThreadPoolExecutor(8) as pool:
        results = dict(zip(queries, pool.map(lambda q: execute(run, table("bigquery") + q), queries.values()), strict=True))
        old = dated()
        before = dict(zip(old, pool.map(lambda q: execute(run, table("bigquery", old=True) + q), old.values()), strict=True))
    refused = [f"{case}: {result}" for found in (results, before) for case, result in found.items() if isinstance(result, str)]
    if refused:
        sys.exit(f"BigQuery refuses {len(refused)} cases, nothing stored. The first: {refused[0]}")
    document = {"engine": engine, "date": dt.date.today().isoformat(), "cases": results, "before_1970": before}
    EXPECTED.write_text(json.dumps(document, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return results


# -- candidates --------------------------------------------------------------------


def rewriter(target: str, step: str | None = None, forced: dict[str, str | None] | None = None) -> SqlRewriter:
    """The tool itself, made to use `step` for the function `forced["key"]`, or for all of them
    when it is None. Without a step: as it ships."""
    project = Path(tempfile.mkdtemp())
    (project / "models").mkdir()
    (project / "dbt_project.yml").write_text("name: p\nversion: 1.0.0\nprofile: p\n", encoding="utf-8")
    (project / "profiles.yml").write_text(
        yaml.safe_dump({"p": {"target": target, "outputs": {d: {"type": d, **o} for d, o in OUTPUTS.items()}}}), encoding="utf-8"
    )
    (project / "dbt_portable.yml").write_text("connectors: {trino: iceberg}\n", encoding="utf-8")

    def _evidence(dialect: str, key: str) -> ev.Verdict | None:
        if step is None or (forced and forced["key"] not in (None, key)):
            return ev.bundled_evidence(dialect, key)
        return ev.Verdict(step, CONFIDENCE_RUN, portable=False)

    return SqlRewriter(
        "bigquery",
        [target],
        lambda name: Macro(True, "compile-verified"),
        coexist=False,
        compile_check=lambda rewrites: compile_check(load_project_config(project), rewrites),
        render_calls=lambda calls: render_calls(load_project_config(project), calls, target),
        evidence=_evidence,
    )


def candidate(tool: SqlRewriter, step: str, query: str) -> str | None:
    """The query with this step applied, or None if the step has nothing for it."""
    if step == ev.UNCHANGED:
        return query
    fixed = tool.fix(query)
    if step == ev.NATIVE and any(f"select id, {case} as r" in query for case in CASES["order"]):
        return fixed  # already in the right order: nothing to write
    return None if fixed == query or "{{" in fixed else fixed


_OVER = re.compile(r"\s+over\s*\(")


def key_of(case: str) -> str:
    if case in CASES["order"]:
        return NULLS_ORDER
    call, *window = _OVER.split(CASES["counts_for"].get(case, case))
    return ev.function_key(parse(call, "bigquery"), bool(window), case) or case


def assess(target: str, wanted: dict[str, list]) -> dict:
    run, engine = TARGETS[target]()
    rows, old_rows, before = table(target), table(target, old=True), before_1970()
    everything = {c: q for c, q in statements().items() if isinstance(wanted.get(c), list)}
    queries = {c: q for c, q in everything.items() if c not in CASES["caveats"]}
    emulator = target == "snowflake"
    by_function: dict[str, list[str]] = {}
    for case in queries:
        by_function.setdefault(key_of(case), []).append(case)

    forced: dict[str, str | None] = {"key": None}
    detector = SqlDetector("bigquery", target)
    tools = {step: rewriter(target, step, forced) for step in ev.STEPS if step != ev.UNCHANGED}
    for tool in tools.values():
        tool.prepare(everything.values())  # one dbt run for every macro

    def _try(step: str, case: str) -> dict:
        forced["key"] = key_of(case)
        sql = everything[case] if step == ev.UNCHANGED else candidate(tools[step], step, everything[case])
        if sql is None:
            return {"sql": None, "ok": False}
        got = execute(run, rows + sql)
        ok = isinstance(got, list) and len(got) == len(wanted[case]) and all(map(same, got, wanted[case]))
        if ok and case in before:
            got = execute(run, old_rows + sql)
            ok = isinstance(got, list) and all(map(same, got, before[case]))
        shown = sql.removeprefix("select id, ").removeprefix("select g, ").split(" as r from src")[0]
        return {"sql": shown, "ok": ok} if ok else {"sql": shown, "ok": ok, "got": got}

    functions: dict[str, dict] = {}
    for key, cases in sorted(by_function.items()):
        attempts: dict[str, dict] = {}
        chosen = None
        calls = {case: CASES["counts_for"].get(case, case) for case in cases}
        read_the_same = [case for case, c in calls.items() if not detector.check(_OVER.split(c)[0], c.split("(")[0])]
        portable = len(read_the_same) == len(cases)
        # What reads as BigQuery's own SQL is converted first, even if the engine takes it too.
        steps = ev.STEPS if portable else (*ev.STEPS[1:], ev.UNCHANGED)
        if emulator and not portable and not all(case in CASES["documented_on_snowflake"] for case in cases):
            steps = ev.STEPS[1:]  # it also reads BigQuery's SQL: that proves nothing
        older = any(case in CASES["rewritten_anyway"].get(target, ()) for case in cases)
        if older:
            steps = (ev.NATIVE,)
        for step in steps:
            results = attempts[step] = {case: _try(step, case) for case in cases}
            if all(r["ok"] for r in results.values()):
                chosen = step
                break
        if chosen:
            functions[key] = {"step": chosen, "cases": {c: r["sql"] for c, r in attempts[chosen].items()}}
        else:
            tried = {s: r for s, r in attempts.items() if any(x["sql"] for x in r.values())}
            failures = {s: {c: x for c, x in r.items() if not x["ok"] and x["sql"]} for s, r in tried.items()}
            functions[key] = {"step": None, "failures": failures}
        if older or read_the_same and not all(_try(ev.UNCHANGED, case)["ok"] for case in read_the_same):
            functions[key]["portable"] = False
    for case, caveat in CASES["caveats"].items():
        function = functions.get(ev.function_key(parse(case, "bigquery")) or "")
        if function and function["step"] and not _try(function["step"], case)["ok"]:
            function["caveat"] = caveat
    return {"engine": engine, "date": dt.date.today().isoformat(), "emulator": emulator, "functions": functions}


def main() -> int:
    arguments = [a for a in sys.argv[1:] if not a.startswith("--")]
    wanted = expected("--bigquery" in sys.argv)
    stored = json.loads(ev.EVIDENCE_PATH.read_text(encoding="utf-8")) if ev.EVIDENCE_PATH.exists() else {}
    targets = arguments or list(ENGINES)
    failed = False
    with ThreadPoolExecutor(3) as pool:
        running = {pool.submit(assess, target, wanted): target for target in targets}
        for done in as_completed(running):
            target = running[done]
            if done.exception():  # the others keep what they proved
                failed = True
                print(f"{target:<11}nothing stored: {str(done.exception())[:200]}")
                continue
            stored[target] = result = done.result()
            steps = [f["step"] for f in result["functions"].values()]
            print(f"{target:<11}{result['engine']:<34}{sum(s is not None for s in steps)}/{len(steps)} functions proven")
            text = json.dumps(stored, indent=1, ensure_ascii=False, sort_keys=True) + "\n"
            ev.EVIDENCE_PATH.write_text(text, encoding="utf-8")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
