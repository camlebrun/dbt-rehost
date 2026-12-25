"""Builds `examples/fuel` on BigQuery, converts it for every target, builds it there twice (the
second run is incremental) and compares each table with BigQuery's.

    FUEL_BQ_PROJECT=<project> python conformance/project.py [target ...] [--coexist] [--bigquery]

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

PROJECT = run.HERE.parent / "examples" / "fuel"
EXPECTED = run.HERE / "expected_project.json"
SCHEMA = "dbt_portable_fuel"
TABLES = {
    "dim_stations": "station_id",
    "fct_daily_prices": "daily_price_id",
    "fct_app_sessions": "session_id",
    "mart_weekly_fuel_prices": "weekly_id",
    "mart_monthly_station_ranking": "ranking_id",
    "mart_latest_prices": "price_id",
}


def build(target: str, folder: Path) -> dict[str, dict]:
    """In its own process: dbt keeps global state, and the emulator lives in the process."""
    os.chdir(folder)
    os.environ["DBT_PROFILES_DIR"] = str(folder)
    engine = None
    if target == "snowflake":
        engine, _ = run.ENGINES[target]()  # replaces the connector before dbt imports it
    from dbt.cli.main import dbtRunner

    common = ["--target", target, "--quiet"]
    models = ["build", "--exclude", "resource_type:seed"]
    # --full-refresh: a container keeps the tables of the previous execution.
    for arguments in (["seed", "--full-refresh"], [*models, "--full-refresh"], models):
        result = dbtRunner().invoke([*arguments, *common])
        if not result.success:
            for r in result.result or []:
                if str(r.status) in ("error", "fail"):
                    print(f"{target}: {r.node.name}: {' '.join(str(r.message).split())[:600]}")
            if result.exception:
                print(f"{target}: {result.exception}")
            sys.exit(1)
    if target == "duckdb":
        import duckdb

        con = duckdb.connect(str(folder / "fuel.duckdb"))
        con.execute("set timezone = 'UTC'")
        engine = lambda sql: con.execute(sql).fetchall()  # noqa: E731
    elif target == "bigquery":
        engine, _ = run._bigquery()
    engine = engine or run.ENGINES[target]()[0]
    tables = {}
    columns = json.loads(os.environ["COLUMNS_JSON"]) if "COLUMNS_JSON" in os.environ else _columns(folder)
    for table, key in TABLES.items():
        names = columns[table]
        rows = engine(f"select {', '.join(names)} from {SCHEMA}.{table} order by {key}")
        tables[table] = {"columns": names, "rows": [[run.plain(v) for v in row] for row in rows]}
    return tables


def _columns(folder: Path) -> dict[str, list[str]]:
    from google.cloud import bigquery

    client = bigquery.Client(project=os.environ["FUEL_BQ_PROJECT"])
    return {t: [c.name for c in client.get_table(f"{SCHEMA}.{t}").schema] for t in TABLES}


def convert_and_build(target: str) -> tuple[str, dict | None, str]:
    folder = Path(tempfile.mkdtemp()) / "fuel"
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
    environment = dict(os.environ, FUEL_SCHEMA=SCHEMA)
    if target != "bigquery":
        expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
        environment["COLUMNS_JSON"] = json.dumps({t: v["columns"] for t, v in expected.items()})
    output = folder / "tables.json"
    done = subprocess.run(
        [sys.executable, __file__, "--build", target, str(folder), str(output)], env=environment, capture_output=True, text=True
    )
    if not output.exists():
        return target, None, f"{automatic}\n{done.stdout[-3000:]}{done.stderr[-1500:]}\n(in {folder})"
    return target, json.loads(output.read_text(encoding="utf-8")), automatic


def _last_decimal(a: object, b: object) -> bool:
    """An average rounded to 4 decimals: its division isn't exact on every engine."""
    numbers = isinstance(a, float) and isinstance(b, float)
    return numbers and abs(a - b) < 0.000101  # type: ignore[operator]


def compare(expected: dict, got: dict) -> list[str]:
    differences = []
    for table, want in expected.items():
        rows = got[table]["rows"]
        if len(rows) != len(want["rows"]):
            differences.append(f"{table}: {len(rows)} rows, {len(want['rows'])} expected")
            continue
        for i, column in enumerate(want["columns"]):
            pairs = [(a[i], b[i]) for a, b in zip(rows, want["rows"], strict=True) if not run.same(a[i], b[i])]
            wrong = [(a, b) for a, b in pairs if not _last_decimal(a, b)]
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
            for difference in differences:
                print("   " + difference)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
