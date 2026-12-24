"""The probes compile outside the user's project: what it refuses on the target must not stop `migrate`."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from dbt_portable.cli import main
from dbt_portable.compile_check import render_calls
from dbt_portable.converted import parse_on_target
from dbt_portable.probe_base import _adapter_version
from dbt_portable.project import load_project_config

_SERVER = {"host": "127.0.0.1", "port": 1, "user": "x", "password": "x", "schema": "x"}
OUTPUTS = {
    "duck": {"type": "duckdb", "path": "local.duckdb"},
    "pg": {"type": "postgres", "dbname": "x", **_SERVER},
    "click": {"type": "clickhouse", **_SERVER},
}
REFUSES = """{% macro only_duckdb() %}
{% if target.type != 'duckdb' %}{{ exceptions.raise_compiler_error('no branch for ' ~ target.type) }}{% endif %}1
{% endmacro %}"""


@pytest.fixture
def project(make_project):
    if shutil.which("dbt") is None or "unknown" in map(_adapter_version, ("duckdb", "postgres", "clickhouse")):
        pytest.skip("dbt and its adapters are not all installed")
    folder = make_project(outputs=OUTPUTS)
    for name in ("models", "macros", "seeds"):
        (folder / name).mkdir()
    (folder / "models" / "good.sql").write_text("select n::varchar as t, d + interval 3 day as later from {{ ref('raw') }}")
    (folder / "seeds" / "raw.csv").write_text("n,d\n1,2026-01-05\n")
    return folder


def _files(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def test_a_model_that_refuses_the_target_does_not_stop_migrate(project, tmp_path_factory, capsys):
    (project / "macros" / "m.sql").write_text(REFUSES)
    (project / "models" / "bad.sql").write_text("select {{ only_duckdb() }} as a")
    before, out = _files(project), tmp_path_factory.mktemp("report") / "report.md"
    command = ["--project-dir", str(project), "migrate", "--dialect-input", "duckdb", "--target", "postgres"]
    assert main([*command, "--dry-run", "--report", str(out)]) == 0
    assert _files(project) == before
    report = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    assert report["summary"]["files_scanned"] >= 2
    assert report["dbt_on_target"]["status"] == "refused"
    for shown in (report["dbt_on_target"]["message"], out.read_text(encoding="utf-8"), capsys.readouterr().out):
        assert "no branch for postgres" in shown and "only_duckdb" in shown and "bad" in shown
    assert "there may be others" in " ".join(out.read_text(encoding="utf-8").split())


@pytest.mark.parametrize("dispatched", [False, True])
def test_a_macro_of_dbt_replaced_by_the_project_or_a_package(project, dispatched):
    settings = yaml.safe_load((project / "dbt_project.yml").read_text())
    settings["vars"] = {"length": 42}
    if dispatched:
        package = project / "dbt_packages" / "shim"
        (package / "macros").mkdir(parents=True)
        (package / "dbt_project.yml").write_text("name: shim\nversion: 1.0.0\n")
        (project / "packages.yml").write_text("packages:\n  - local: ./dbt_packages/shim\n")
        settings["dispatch"] = [{"macro_namespace": "dbt", "search_order": ["test_project", "shim", "dbt"]}]
        macro = package / "macros" / "o.sql"
    else:
        macro = project / "macros" / "o.sql"
    macro.write_text("{% macro postgres__type_string() %}varchar({{ var('length') }}){% endmacro %}")
    (project / "dbt_project.yml").write_text(yaml.safe_dump(settings))
    before = _files(project)
    assert render_calls(load_project_config(project), ["dbt.type_string()"], "postgres") == ["varchar(42)"]
    assert _files(project) == before


_CONDITIONAL = "\"{{ 'my-project' if target.type == 'bigquery' else target.database }}\""


@pytest.mark.parametrize(("source", "database"), [("bigquery", "my-project"), ("duckdb", _CONDITIONAL)])
def test_a_source_with_a_database_is_read_on_clickhouse(project, source, database):
    (project / "models" / "s.yml").write_text(
        f"version: 2\nsources:\n  - name: raw_db\n    database: {database}\n    schema: s\n    tables:\n      - name: t\n"
    )
    (project / "models" / "good.sql").write_text("select a from {{ source('raw_db', 't') }}")
    config = load_project_config(project)
    if source == "duckdb":
        assert parse_on_target(config, "clickhouse", []).status == "refused"
    assert main(["--project-dir", str(project), "migrate", "--dialect-input", source, "--target", "clickhouse", "--yes"]) == 0
    assert parse_on_target(config, "clickhouse", []).status == "read"


def test_the_pending_text_is_what_dbt_reads(project):
    config, model = load_project_config(project), project / "models" / "good.sql"
    text = model.read_text()
    refused = parse_on_target(config, "postgres", [(model, text, "{{ exceptions.raise_compiler_error('pending') }}")])
    assert refused.status == "refused" and "pending" in refused.message
    assert model.read_text() == text


def test_every_model_is_seen_whatever_its_folder(project):
    """dbt doesn't follow a link to a folder: a model there would be missing, and its children refused."""
    for path, sql in {
        "staging/one/changed.sql": "select 1 as a",
        "staging/two/deep/same.sql": "select 1 as a",
        "child.sql": "select * from {{ ref('same') }} join {{ ref('changed') }} using (a)",
    }.items():
        (project / "models" / path).parent.mkdir(parents=True, exist_ok=True)
        (project / "models" / path).write_text(sql)
    changed = project / "models" / "staging" / "one" / "changed.sql"
    found = parse_on_target(load_project_config(project), "postgres", [(changed, "", "select 2 as a")])
    assert (found.status, found.message) == ("read", "")
