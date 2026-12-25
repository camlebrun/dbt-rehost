"""`migrate`, `coexist`, `diff` and `analyze` read the types that are missing, and never stop because of it."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from dbt_portable import warehouse_types
from dbt_portable.cli import main
from dbt_portable.project import load_project_config

FCT = "with a as (select cast(raw_day as date) as d from {{ ref('stg') }})\nselect date_trunc('month', d) as m from a"
WRITTEN = "cast(date_trunc('month', d) as timestamp)"


def _files(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


@pytest.fixture
def project(make_project, tmp_path):
    """Built on DuckDB, in a database whose path is relative to the project."""
    if not shutil.which("dbt"):
        pytest.skip("dbt is not installed")
    folder = tmp_path / "project"
    folder.mkdir()
    server = {"host": "127.0.0.1", "port": 1, "user": "x", "password": "x", "schema": "x", "dbname": "x"}
    outputs = {"dev": {"type": "duckdb", "path": "db.duckdb"}, "pg": {"type": "postgres", **server}}
    make_project(outputs=outputs, project_dir=folder)
    (folder / "models").mkdir()
    (folder / "macros").mkdir()
    (folder / "models" / "stg.sql").write_text("select '2026-01-05' as raw_day, 7 as station_id")
    (folder / "models" / "fct.sql").write_text(FCT)
    subprocess.run(["dbt", "run"], cwd=folder, check=True, capture_output=True)
    shutil.rmtree(folder / "target")
    shutil.rmtree(folder / "logs")
    return folder


@pytest.fixture
def asked(monkeypatch):
    """The `--select` of each time dbt is started to read types."""
    seen: list[list[str]] = []
    run = warehouse_types.run_dbt

    def spy(config, folder, dialect, command, **kwargs):
        seen.append([word for word in command if word.startswith("path:")])
        return run(config, folder, dialect, command, **kwargs)

    monkeypatch.setattr(warehouse_types, "run_dbt", spy)
    return seen


def run(project, command, *args, source="duckdb"):
    return main(["--project-dir", str(project), command, "--dialect-input", source, "--target", "postgres", *args])


def _shown(capsys) -> str:
    output = capsys.readouterr()
    return " ".join((output.out + output.err).split())


def test_only_what_is_missing_is_asked(project, asked):
    config = load_project_config(project)
    models = [project / "models" / "stg.sql", project / "models" / "fct.sql"]
    first = warehouse_types.for_command(config, "duckdb", models, write=True)
    assert first.unknown == {} and first.of(models[1])["d"] == "date"
    assert asked
    asked.clear()
    again = warehouse_types.for_command(config, "duckdb", models, write=True)
    assert asked == [] and again.models == first.models
    models[1].write_text(FCT + " where d is not null")
    changed = warehouse_types.for_command(config, "duckdb", models, write=True)
    assert asked[0] == ["path:models/fct.sql"] and changed.of(models[1])["d"] == "date"
    assert set(json.loads((project / warehouse_types.TYPES_FILE).read_text())["models"]) == {"models/stg.sql", "models/fct.sql"}


def test_one_model_limits_the_reading(project, asked):
    assert run(project, "migrate", "--yes", "--model", "stg") == 0
    assert asked[0] == ["path:models/stg.sql"]
    assert list(json.loads((project / warehouse_types.TYPES_FILE).read_text())["models"]) == ["models/stg.sql"]


def test_nothing_is_asked_from_bigquery(project, asked):
    known = warehouse_types.for_command(load_project_config(project), "bigquery", [project / "models" / "fct.sql"], write=True)
    assert asked == [] and known.asked == [] and known.unknown == {}


@pytest.mark.parametrize("command", [["migrate", "--dry-run"], ["coexist", "--dry-run"], ["diff"], ["analyze"]])
def test_a_command_that_writes_nothing_uses_the_types_and_leaves_the_project_alone(project, command, tmp_path, asked):
    before = _files(project)
    out = tmp_path / "out" / "report.md"
    option = "--report" if "--dry-run" in command else "--out"
    assert run(project, *command, option, str(out)) == 0
    assert _files(project) == before and asked
    if command[0] != "diff":
        assert json.loads(out.with_suffix(".json").read_text())["summary"]["types"] == {
            "models": 2, "known": 2, "unknown": [], "to_do": None,
        }
        assert "| Models whose types are known | 2 of 2 |" in out.read_text()
    if command[0] == "migrate":
        assert WRITTEN in out.read_text()  # only written when `d` is known to be a date


def test_a_model_that_is_not_built_does_not_stop_the_others(project, tmp_path, capsys):
    (project / "models" / "later.sql").write_text("select 1 as n")
    (project / "models" / "reads_later.sql").write_text("select * from {{ ref('later') }}")
    out = tmp_path / "out" / "report.md"
    assert run(project, "migrate", "--yes", "--report", str(out)) == 0
    types = json.loads(out.with_suffix(".json").read_text())["summary"]["types"]
    reason = "not built in the database: later"
    assert (types["known"], types["models"]) == (3, 4)
    assert types["unknown"] == [{"file": "models/reads_later.sql", "model": "reads_later", "reason": reason}]
    text = " ".join(out.read_text().split())
    for shown in (_shown(capsys), text):
        assert "reads_later" in shown and reason in shown and "dbt build --target dev" in shown
    assert "| Models whose types are known | 3 of 4 |" in text


def _no_answer(project):
    profiles = yaml.safe_load((project / "profiles.yml").read_text())
    profiles["test_profile"]["outputs"]["dev"]["path"] = str(project / "missing" / "db.duckdb")
    (project / "profiles.yml").write_text(yaml.safe_dump(profiles))


def _no_adapter(project):
    real = warehouse_types.run_dbt

    def broken(config, folder, dialect, command, **kwargs):
        done = real(config, folder, dialect, ["--version"])
        said = "Encountered an error:\nRuntime Error\n  Could not find adapter type duckdb!"
        return subprocess.CompletedProcess(done.args, 2, said, "")

    return broken


def _no_dbt(project):
    def missing(*args, **kwargs):
        raise FileNotFoundError("dbt")

    return missing


@pytest.mark.parametrize(
    ("broken", "reason"), [(_no_answer, "missing/db.duckdb"), (_no_adapter, "Could not find adapter type"), (_no_dbt, "dbt")]
)
def test_without_an_answer_the_command_goes_on(project, monkeypatch, capsys, broken, reason):
    if instead := broken(project):
        monkeypatch.setattr(warehouse_types, "run_dbt", instead)
    assert run(project, "migrate", "--yes") == 0
    shown = _shown(capsys)
    assert "Types unknown for 2 of 2 model(s)" in shown
    assert reason.replace(" ", "") in shown.replace(" ", "")  # the screen may cut a long path anywhere
    assert (project / "models" / "fct.sql").read_text() == FCT
    assert not (project / warehouse_types.TYPES_FILE).exists()


def test_a_source_that_is_not_in_the_profile_does_not_stop_the_reading(project):
    known = warehouse_types.for_command(load_project_config(project), "trino", [project / "models" / "fct.sql"], write=True)
    assert "trino" in known.unknown["models/fct.sql"]


def test_a_database_that_does_not_answer_stops_the_reading(project, monkeypatch, tmp_path):
    fake = tmp_path / "bin" / "dbt"
    fake.parent.mkdir()
    fake.write_text("#!/bin/sh\nexec sleep 30\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", str(fake.parent), prepend=":")
    before = _files(project)
    known = warehouse_types.for_command(
        load_project_config(project), "duckdb", [project / "models" / "fct.sql"], write=True, timeout=0.5
    )
    assert "no answer after 0.5 s" in known.unknown["models/fct.sql"]
    assert _files(project) == before


def test_no_types_stays_offline_and_still_uses_the_file(project, asked, tmp_path, capsys):
    out = tmp_path / "out" / "report.md"
    assert run(project, "analyze", "--no-types", "--out", str(out)) == 0
    assert asked == [] and "--no-types" in _shown(capsys)
    types = json.loads(out.with_suffix(".json").read_text())["summary"]["types"]
    assert types["known"] == 0 and {u["model"] for u in types["unknown"]} == {"stg", "fct"}

    assert main(["--project-dir", str(project), "types", "--dialect-input", "duckdb"]) == 0
    asked.clear()
    assert run(project, "migrate", "--dry-run", "--no-types", "--report", str(out)) == 0
    assert asked == [] and WRITTEN in out.read_text()
