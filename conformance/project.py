"""Builds `examples/fuel` on BigQuery, converts it for every target, builds it there twice (the
second run is incremental) and compares each table with BigQuery's.

    FUEL_BQ_PROJECT=<project> python conformance/project.py [target ...] [--coexist] [--bigquery] [--retail]

`--retail` takes `examples/retail` and RETAIL_BQ_PROJECT instead. A part of it can't be automatic: a table that isn't
built is a failure only if nothing was reported in its model, nor in what it reads.

`--coexist` converts it once for all the dialects instead: the same files run everywhere.

Development only. BigQuery's tables are kept in `expected_project.json`; `--bigquery` builds
them again, in datasets named dbt_portable_fuel*.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import run

from dbt_portable.sql_rewriter import HALFWAY

EXAMPLE = "retail" if "--retail" in sys.argv else "fuel"
PROJECT = run.HERE.parent / "examples" / EXAMPLE
EXPECTED = run.HERE / ("expected_project.json" if EXAMPLE == "fuel" else f"expected_{EXAMPLE}.json")
SCHEMA = f"dbt_portable_{EXAMPLE}"
FUEL = {
    "dim_stations": "station_id",
    "fct_daily_prices": "daily_price_id",
    "fct_app_sessions": "session_id",
    "mart_weekly_fuel_prices": "weekly_id",
    "mart_monthly_station_ranking": "ranking_id",
    "mart_latest_prices": "price_id",
}
RETAIL = {
    "dim_customers": "customer_id",
    "dim_dates": "date_day",
    "dim_products": "product_id",
    "fct_daily_sales": "date_day",
    "fct_orders": "order_id",
    "fct_returns": "category, return_reason",
    "mart_basket_pairs": "first_product_id, second_product_id",
    "mart_categories": "product_id",
    "mart_cohorts": "cohort, months_later",
    "mart_customer_rfm": "customer_id",
    "mart_event_gaps": "event_id",
    "mart_funnel": "device_os",
    "mart_monthly_revenue": "month",
    "mart_order_documents": "order_id",
    "mart_payment_methods": "order_id",
    "mart_sessions": "customer_id, session_number",
    "mart_tag_sales": "tag",
    "mart_top_products": "quarter, category, position",
    "mart_viewed_products": "product_id",
}
TABLES = RETAIL if EXAMPLE == "retail" else FUEL


def build(target: str, folder: Path) -> dict[str, dict]:
    """In its own process: dbt keeps global state, and the emulator lives in the process. A table that isn't built
    gives `{"error": ...}`."""
    os.chdir(folder)
    os.environ["DBT_PROFILES_DIR"] = str(folder)
    engine = None
    if target == "snowflake":
        engine, _ = run.ENGINES[target]()  # replaces the connector before dbt imports it
    from dbt.cli.main import dbtRunner

    common = ["--target", target, "--quiet"]
    models = ["build", "--exclude", "resource_type:seed"]
    # --full-refresh: a container keeps the tables of the previous execution.
    broken: dict[str, str] = {}
    for arguments in (["seed", "--full-refresh"], [*models, "--full-refresh"], models):
        result = dbtRunner().invoke([*arguments, *common])
        for r in result.result or []:
            if str(r.status) in ("error", "fail", "skipped") and r.node.name not in broken:
                broken[r.node.name] = f"{r.status}: {' '.join(str(r.message).split())[:600]}"
        if result.exception or (arguments[0] == "seed" and not result.success):
            print(f"{target}: {result.exception or broken}")
            sys.exit(1)
    if target == "duckdb":
        import duckdb

        con = duckdb.connect(str(folder / f"{EXAMPLE}.duckdb"))
        con.execute("set timezone = 'UTC'")
        engine = lambda sql: con.execute(sql).fetchall()  # noqa: E731
    elif target == "bigquery":
        engine, _ = run._bigquery()
    engine = engine or run.ENGINES[target]()[0]
    tables = {}
    columns = json.loads(os.environ["COLUMNS_JSON"]) if "COLUMNS_JSON" in os.environ else _columns(folder)
    for name, error in broken.items():
        if name not in TABLES:
            tables[name] = {"error": error}
    for table, key in TABLES.items():
        if table in broken:
            tables[table] = {"error": broken[table]}
            continue
        names = columns[table]
        rows = engine(f"select {', '.join(names)} from {SCHEMA}.{table} order by {key}")
        tables[table] = {"columns": names, "rows": [[run.plain(v) for v in row] for row in rows]}
    return tables


def _columns(folder: Path) -> dict[str, list[str]]:
    from google.cloud import bigquery

    client = bigquery.Client(project=os.environ[f"{EXAMPLE.upper()}_BQ_PROJECT"])
    return {t: [c.name for c in client.get_table(f"{SCHEMA}.{t}").schema] for t in TABLES}


def convert_and_build(target: str) -> tuple[str, dict | None, str]:
    folder = Path(tempfile.mkdtemp()) / EXAMPLE
    shutil.copytree(PROJECT, folder, ignore=shutil.ignore_patterns("target", "logs", "*.duckdb*"))
    automatic = ""
    if target != "bigquery":
        mode = ["coexist", "--rewrite-qualify"] if "--coexist" in sys.argv else ["migrate", "--target", target]
        command = [sys.executable, "-m", "dbt_portable", "--project-dir", str(folder), *mode, "--yes"]
        done = subprocess.run([*command, "--report", str(folder / "report.md")], capture_output=True, text=True)
        if done.returncode:
            return target, None, done.stdout + done.stderr
        summary = json.loads((folder / "report.json").read_text(encoding="utf-8"))["summary"]
        automatic = f"{summary['findings']} findings, {summary['automatic_percent']} % automatic"
    environment = {**os.environ, f"{EXAMPLE.upper()}_SCHEMA": SCHEMA}
    if target != "bigquery":
        expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
        environment["COLUMNS_JSON"] = json.dumps({t: v["columns"] for t, v in expected.items()})
    output = folder / "tables.json"
    done = subprocess.run(
        [sys.executable, __file__, "--build", target, str(folder), str(output), *(["--retail"] if EXAMPLE == "retail" else [])],
        env=environment,
        capture_output=True,
        text=True,
    )
    if not output.exists():
        return target, None, f"{automatic}\n{done.stdout[-3000:]}{done.stderr[-1500:]}\n(in {folder})"
    tables = json.loads(output.read_text(encoding="utf-8"))
    if target != "bigquery":
        by_hand, halfway = _reported(folder)
        for name, table in tables.items():
            upstream = _upstream(folder, name)
            if "error" in table and (reported := sorted(by_hand & upstream)):
                table["by_hand"] = reported
            table["halfway"] = bool(halfway & upstream)
    return target, tables, f"{automatic} (in {folder})" if EXAMPLE == "retail" else automatic


def _reported(folder: Path) -> tuple[set[str], set[str]]:
    """The models with a finding left to a human, and those where the report says that a rounding can differ."""
    findings = json.loads((folder / "report.json").read_text(encoding="utf-8"))["findings"]
    halfway = {Path(f["file"]).stem for f in findings if any(HALFWAY in (e["caveat"] or "") for e in f["evidence"] or [])}
    return {Path(f["file"]).stem for f in findings if f["status"] == "manual"}, halfway


def _upstream(folder: Path, name: str) -> set[str]:
    """The model or the test, and all that it reads."""
    nodes = json.loads((folder / "target" / "manifest.json").read_text(encoding="utf-8"))["nodes"]
    names, left = set(), [key for key, node in nodes.items() if node["name"] == name]
    while left:
        node = nodes.get(left.pop())
        if node and node["name"] not in names:
            names.add(node["name"])
            left += node["depends_on"]["nodes"]
    return names


def _last_decimal(a: object, b: object) -> bool:
    """An average rounded to 4 decimals: its division isn't exact on every engine."""
    numbers = isinstance(a, float) and isinstance(b, float)
    return numbers and abs(a - b) < 0.000101  # type: ignore[operator]


def _cents(a: object, b: object) -> bool:
    """An amount, or a sum of amounts, whose halves were rounded to the other side."""
    numbers = isinstance(a, (int, float)) and isinstance(b, (int, float))
    return numbers and abs(a - b) <= max(0.0101, abs(b) * 0.0001)  # type: ignore[operator]


def compare(expected: dict, got: dict) -> list[str]:
    differences = []
    for table, result in got.items():
        if "error" in result and "by_hand" not in result:
            differences.append(f"{table}: {result['error']}")
    for table, want in expected.items():
        if "error" in got[table]:
            continue
        rows = got[table]["rows"]
        if len(rows) != len(want["rows"]):
            differences.append(f"{table}: {len(rows)} rows, {len(want['rows'])} expected")
            continue
        for i, column in enumerate(want["columns"]):
            pairs = [(a[i], b[i]) for a, b in zip(rows, want["rows"], strict=True) if not run.same(a[i], b[i])]
            wrong = [(a, b) for a, b in pairs if not _last_decimal(a, b)]
            if got[table].get("halfway") and wrong and all(_cents(a, b) for a, b in wrong):
                largest = max(abs(a - b) for a, b in wrong)
                print(f"   to check, as reported: {table}.{column}, {len(wrong)} of {len(rows)} differ by {largest:.2f} at most")
                wrong = []
            if len(pairs) > len(wrong):
                print(f"   note: {table}.{column}, {len(pairs) - len(wrong)} of {len(rows)} averages differ by 0.0001 (rounding)")
            if wrong:
                differences.append(f"{table}.{column}: {len(wrong)} of {len(rows)} differ, {wrong[0][0]!r} for {wrong[0][1]!r}")
    return differences


def main() -> int:
    if "--build" in sys.argv:
        target, folder, output = sys.argv[2:5]
        Path(output).write_text(json.dumps(build(target, Path(folder))), encoding="utf-8")
        return 0
    if "--bigquery" in sys.argv or not EXPECTED.exists():
        _, tables, message = convert_and_build("bigquery")
        if tables is None:
            print(message)
            return 1
        if errors := {name: table["error"] for name, table in tables.items() if "error" in table}:
            print(f"bigquery refuses it, nothing stored: {errors}")
            return 1
        EXPECTED.write_text(json.dumps(tables, ensure_ascii=False) + "\n", encoding="utf-8")
        print("bigquery   " + ", ".join(f"{t} {len(v['rows'])}" for t, v in tables.items()))
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    targets = [a for a in sys.argv[1:] if not a.startswith("--")] or list(run.ENGINES)
    failed = False
    with ThreadPoolExecutor(2) as pool:
        for target, tables, message in pool.map(convert_and_build, targets):
            differences = compare(expected, tables) if tables else ["not built"]
            failed = failed or bool(differences)
            print(f"{target:<11}{'same values as BigQuery' if not differences else 'DIFFERENT'}: {message}")
            left = {name: table["by_hand"] for name, table in (tables or {}).items() if "by_hand" in table}
            if left:
                print(f"   {sum(name in TABLES for name in left)} of {len(TABLES)} tables not built, left by hand in:", end=" ")
                print(", ".join(sorted({model for models in left.values() for model in models})))
            for difference in differences:
                print("   " + difference)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
