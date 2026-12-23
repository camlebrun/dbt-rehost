"""Real `dbt compile` probes against unreachable servers with fake credentials:
proves no dialect needs a live warehouse to be probed. Each dialect is skipped
when its adapter isn't installed.
"""

from __future__ import annotations

import json
import shutil

import pytest

from dbt_portable.compile_check import compile_check, render_calls
from dbt_portable.constants import CAST_TYPE_CANDIDATES, FUNCTION_MAP_CACHE_PATH, TYPE_MAP_CACHE_PATH
from dbt_portable.function_probe import FUNCTION_CANDIDATES, KEYWORD_CANDIDATES
from dbt_portable.probe_base import _adapter_version
from dbt_portable.project import load_project_config
from dbt_portable.type_probe import TypeProber

_UNREACHABLE = {"host": "127.0.0.1", "port": 1, "user": "x", "schema": "x"}
OUTPUTS = {
    "bigquery": {"method": "oauth-secrets", "token": "fake", "project": "x", "dataset": "x"},
    "clickhouse": {**_UNREACHABLE, "password": "x"},
    "duckdb": {"path": ":memory:"},
    "postgres": {**_UNREACHABLE, "password": "x", "dbname": "x"},
    "snowflake": {"account": "fake", "user": "x", "password": "x", "database": "x", "warehouse": "x", "schema": "x"},
    "trino": {**_UNREACHABLE, "method": "none", "database": "x"},
}


@pytest.mark.parametrize("dialect", sorted(OUTPUTS))
def test_types_are_probed_without_a_server(dialect, make_project, tmp_path):
    if shutil.which("dbt") is None or _adapter_version(dialect) == "unknown":
        pytest.skip(f"dbt-{dialect} is not installed")
    project_dir = make_project(outputs={"dev": {"type": dialect, **OUTPUTS[dialect]}}, connectors={"trino": "iceberg"})
    (project_dir / "models").mkdir()
    prober = TypeProber(load_project_config(project_dir), cache_path=tmp_path / "types.json")
    assert set(prober.get(dialect)) == set(CAST_TYPE_CANDIDATES)


@pytest.mark.parametrize(
    ("path", "result_key", "names"),
    [
        (TYPE_MAP_CACHE_PATH, "types", set(CAST_TYPE_CANDIDATES)),
        (FUNCTION_MAP_CACHE_PATH, "functions", set(FUNCTION_CANDIDATES) | set(KEYWORD_CANDIDATES)),
    ],
)
def test_bundled_cache_has_one_entry_per_dialect_and_no_pairs(path, result_key, names):
    cache = json.loads(path.read_text(encoding="utf-8"))
    assert set(cache) == {"bigquery", "clickhouse", "duckdb", "postgres", "snowflake", "trino:iceberg"}
    for entry in cache.values():
        assert set(entry[result_key]) == set(entry["confidence"]) == names


def test_compile_check_accepts_only_what_comes_out_untouched(make_project):
    dialects = ("duckdb", "postgres")
    if shutil.which("dbt") is None or "unknown" in map(_adapter_version, dialects):
        pytest.skip("dbt-duckdb and dbt-postgres are not both installed")
    project_dir = make_project(outputs={d: {"type": d, **OUTPUTS[d]} for d in dialects})
    (project_dir / "models").mkdir()
    good = {"duckdb": "if(a, 'x', 'y')", "postgres": "case when a then 'x' else 'y' end"}
    run_by_jinja = {"duckdb": "f(a)", "postgres": "f({{ 1 }})"}
    assert compile_check(load_project_config(project_dir), [good, run_by_jinja]) == [True, False]


def test_render_calls_gives_the_sql_of_the_target(make_project):
    if shutil.which("dbt") is None or _adapter_version("duckdb") == "unknown":
        pytest.skip("dbt-duckdb is not installed")
    project_dir = make_project(outputs={"dev": {"type": "duckdb", **OUTPUTS["duckdb"]}})
    (project_dir / "models").mkdir()
    # Not safe_cast: older dbt-duckdb versions, the last ones for Python 3.10, render a plain cast.
    calls = ["dbt.cast('__jinja_0__', dbt.type_bigint())", "adapter.quote('type')", "dbt.concat([\"'{#'\", 'a'])"]
    rendered = render_calls(load_project_config(project_dir), calls, "duckdb")
    assert rendered == ["cast(__jinja_0__ as bigint)", '"type"', None]
