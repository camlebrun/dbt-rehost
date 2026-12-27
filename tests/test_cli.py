from __future__ import annotations

import pytest

from dbt_portable import cli
from dbt_portable.converted import OnTarget
from dbt_portable.evidence import Verdict
from dbt_portable.sql_rewriter import Macro


def make_project(tmp_path, outputs=None, connectors=None):
    import yaml

    profile_name = "test_profile"
    outputs = outputs if outputs is not None else {"dev": {"type": "duckdb"}}
    (tmp_path / "dbt_project.yml").write_text(
        yaml.safe_dump({"name": "p", "version": "1.0.0", "profile": profile_name}), encoding="utf-8"
    )
    (tmp_path / "profiles.yml").write_text(
        yaml.safe_dump({profile_name: {"target": "dev", "outputs": outputs}}), encoding="utf-8"
    )
    if connectors is not None:
        (tmp_path / "dbt_portable.yml").write_text(yaml.safe_dump({"connectors": connectors}), encoding="utf-8")
    return tmp_path


def test_doctor_reports_missing_adapter(tmp_path, capsys):
    make_project(tmp_path, outputs={"dev": {"type": "not-a-real-adapter-xyz"}})
    config = cli.load_project_config(tmp_path)
    exit_code = cli.cmd_doctor(config)
    assert exit_code == 1
    assert "not installed" in capsys.readouterr().out


def test_doctor_ok_when_no_outputs_need_missing_adapters(tmp_path, monkeypatch, capsys):
    make_project(tmp_path, outputs={"dev": {"type": "duckdb"}})
    monkeypatch.setattr(cli, "version", lambda dist_name: "1.0.0")
    config = cli.load_project_config(tmp_path)
    exit_code = cli.cmd_doctor(config)
    assert exit_code == 0
    assert "Environment OK" in capsys.readouterr().out


def test_doctor_reports_trino_missing_connector(tmp_path, monkeypatch, capsys):
    make_project(tmp_path, outputs={"dev": {"type": "trino"}})
    monkeypatch.setattr(cli, "version", lambda dist_name: "1.0.0")
    config = cli.load_project_config(tmp_path)
    exit_code = cli.cmd_doctor(config)
    assert exit_code == 1
    assert "requires a connector" in capsys.readouterr().out


def test_init_writes_scaffold(tmp_path, capsys):
    make_project(tmp_path, outputs={"dev": {"type": "duckdb"}, "prod": {"type": "trino"}})
    config = cli.load_project_config(tmp_path)
    exit_code = cli.cmd_init(config, force=False)
    assert exit_code == 0
    written = (tmp_path / "dbt_portable.yml").read_text(encoding="utf-8")
    assert "duckdb" in written
    assert "trino" in written


def test_init_refuses_to_overwrite_without_force(tmp_path):
    make_project(tmp_path)
    (tmp_path / "dbt_portable.yml").write_text("dialects: []\n", encoding="utf-8")
    config = cli.load_project_config(tmp_path)
    assert cli.cmd_init(config, force=False) == 1


def test_init_overwrites_with_force(tmp_path):
    make_project(tmp_path, outputs={"dev": {"type": "bigquery"}})
    (tmp_path / "dbt_portable.yml").write_text("dialects: []\n", encoding="utf-8")
    config = cli.load_project_config(tmp_path)
    assert cli.cmd_init(config, force=True) == 0
    assert "bigquery" in (tmp_path / "dbt_portable.yml").read_text(encoding="utf-8")


def test_dialects_list_command(tmp_path):
    make_project(tmp_path, outputs={"dev": {"type": "duckdb"}, "prod": {"type": "bigquery"}})
    config = cli.load_project_config(tmp_path)
    assert cli.cmd_dialects_list(config) == 0


def test_main_dispatches_doctor(tmp_path, monkeypatch):
    make_project(tmp_path, outputs={"dev": {"type": "duckdb"}})
    monkeypatch.setattr(cli, "version", lambda dist_name: "1.0.0")
    assert cli.main(["--project-dir", str(tmp_path), "doctor"]) == 0


def test_main_dispatches_dialects_list(tmp_path):
    make_project(tmp_path)
    assert cli.main(["--project-dir", str(tmp_path), "dialects", "list"]) == 0


def test_main_reports_project_config_error(tmp_path, capsys):
    exit_code = cli.main(["--project-dir", str(tmp_path), "doctor"])
    assert exit_code == 1
    assert "error" in capsys.readouterr().err


def test_main_init_then_doctor_via_scaffolded_connector(tmp_path, monkeypatch):
    make_project(tmp_path, outputs={"dev": {"type": "trino"}}, connectors={"trino": "iceberg"})
    monkeypatch.setattr(cli, "version", lambda dist_name: "1.0.0")
    assert cli.main(["--project-dir", str(tmp_path), "doctor"]) == 0


@pytest.fixture
def bigquery_project(tmp_path, monkeypatch):
    """A project on BigQuery and DuckDB, with nothing really compiled."""

    class _Types:
        def __init__(self, config):
            pass

        def get(self, dialect, force=False):
            return dict.fromkeys(("string", "int64", "float64", "numeric", "bool", "date", "timestamp"), "x")

    monkeypatch.setattr("dbt_portable.scanner.TypeProber", _Types)
    monkeypatch.setattr("dbt_portable.scanner.probed_macros", lambda *args: lambda name: Macro(True, "compile-verified"))
    monkeypatch.setattr("dbt_portable.scanner.compile_check", lambda config, rewrites: [True] * len(rewrites))
    monkeypatch.setattr("dbt_portable.scanner.render_calls", lambda config, calls, dialect: [f"<{c}>" for c in calls])
    monkeypatch.setattr(cli, "parse_on_target", lambda config, target, changes: OnTarget("read"))
    make_project(tmp_path, outputs={"dev": {"type": "bigquery"}, "local": {"type": "duckdb"}})
    (tmp_path / "models").mkdir()
    (tmp_path / "macros").mkdir()
    (tmp_path / "models" / "a.sql").write_text("select cast(x as string), if(a, b, c)\n", encoding="utf-8")
    return tmp_path


def run(project, *args):
    return cli.main(["--project-dir", str(project), *args])


def test_analyze_defaults_to_the_other_dialects_of_the_project(bigquery_project):
    assert run(bigquery_project, "analyze") == 0
    report = (bigquery_project / "docs" / "cross_database_portability.md").read_text(encoding="utf-8")
    assert "cast(... as string)" in report and "'duckdb'" not in report.split("## Full")[0].split("|---")[0]


def test_coexist_and_migrate_write(bigquery_project):
    model = bigquery_project / "models" / "a.sql"
    original = model.read_text(encoding="utf-8")
    assert run(bigquery_project, "coexist", "--yes") == 0
    assert "target.type == 'bigquery'" in model.read_text(encoding="utf-8")
    model.write_text(original, encoding="utf-8")
    assert run(bigquery_project, "migrate", "--target", "duckdb", "--yes") == 0
    migrated = model.read_text(encoding="utf-8")
    assert "<dbt.cast('x', api.Column.translate_type('string'))>" in migrated
    assert "{{" not in migrated and "target.type" not in migrated


def test_coexist_rewrites_qualify_when_asked(bigquery_project, capsys, monkeypatch):
    proven = Verdict("native", "run-verified")
    monkeypatch.setattr("dbt_portable.sql_rewriter.executed_everywhere", lambda source, dialect: proven)
    model = bigquery_project / "models" / "a.sql"
    sql = "select a from t qualify row_number() over (partition by b order by c desc nulls last) = 1\n"
    model.write_text(sql, encoding="utf-8")
    to_postgres = ("coexist", "--target", "postgres", "--yes")
    assert run(bigquery_project, *to_postgres) == 0
    assert model.read_text(encoding="utf-8") == sql
    out = bigquery_project / "out.md"
    assert run(bigquery_project, "diff", "--target", "postgres", "--rewrite-qualify", "--out", str(out)) == 0
    assert "+where dbt_portable_kept" in out.read_text(encoding="utf-8")
    assert run(bigquery_project, *to_postgres, "--rewrite-qualify") == 0
    assert "qualify" not in model.read_text(encoding="utf-8")


def test_dry_run_and_diff_leave_the_project_alone(bigquery_project):
    model = bigquery_project / "models" / "a.sql"
    original = model.read_text(encoding="utf-8")
    out = bigquery_project / "out" / "report.md"
    assert run(bigquery_project, "coexist", "--dry-run") == 0
    assert run(bigquery_project, "diff", "--mode", "migrate", "--out", str(out)) == 0
    assert model.read_text(encoding="utf-8") == original
    assert "+select <dbt.cast(" in out.read_text(encoding="utf-8")


def test_no_target_left_is_an_error(bigquery_project):
    assert run(bigquery_project, "analyze", "--target", "bigquery") == 1


def test_fix_is_gone():
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["fix", "--yes"])


def test_verify_fails_until_verified_then_on_drift(bigquery_project, monkeypatch, capsys):
    compiled = {"p/models/a.sql": "select 1"}
    monkeypatch.setattr("dbt_portable.verify.compile_project", lambda config, dialect: dict(compiled))
    assert run(bigquery_project, "verify") == 1
    assert run(bigquery_project, "verify", "--update") == 0
    assert run(bigquery_project, "verify") == 0
    compiled["p/models/a.sql"] = "select 2"
    capsys.readouterr()
    assert run(bigquery_project, "verify", "--dialect", "duckdb") == 1
    assert "+select 2" in capsys.readouterr().out


def test_one_model_by_name(bigquery_project, capsys):
    models = bigquery_project / "models"
    for name in ("a", "orders"):
        (models / f"{name}.sql").write_text("select if(a, b, c)\n", encoding="utf-8")
    assert run(bigquery_project, "migrate", "--target", "duckdb", "--yes", "--model", "orders") == 0
    assert "if(a, b, c)" in (models / "a.sql").read_text(encoding="utf-8")
    assert "CASE WHEN" in (models / "orders.sql").read_text(encoding="utf-8")
    assert run(bigquery_project, "migrate", "--target", "duckdb", "--dry-run", "-m", "order") != 0
    output = capsys.readouterr()
    assert "Did you mean: orders" in " ".join((output.out + output.err).split())


@pytest.mark.parametrize(("mode", "applied"), [("--dry-run", False), ("--yes", True)])
def test_rewrites_can_write_a_report(bigquery_project, mode, applied):
    import json

    model = bigquery_project / "models" / "a.sql"
    model.write_text("select\n  cast(x as string),\n  if(a, b, c), date_trunc(d, week(friday))\n", encoding="utf-8")
    before = model.read_text(encoding="utf-8")
    out = bigquery_project / "out" / "report.md"
    assert run(bigquery_project, "migrate", "--target", "duckdb", mode, "--report", str(out)) == 0
    assert (model.read_text(encoding="utf-8") != before) is applied

    report = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    assert (report["command"], report["targets"], report["applied"]) == ("migrate", ["duckdb"], applied)
    assert report["summary"]["files_changed"] == 1 and "+  <dbt.cast(" in report["changes"][0]["diff"]
    found = {i["kind"]: i for i in report["findings"]}
    assert (found["IF(...)"]["line"], found["IF(...)"]["column"], found["IF(...)"]["status"]) == (3, 3, "automatic")
    assert found["DATE_TRUNC(...)"]["status"] == "manual" and found["DATE_TRUNC(...)"]["dialects"] == ["duckdb"]
    assert {i["rule"] for i in report["findings"]} == {"sql-expressions"}


def _model(project, sql):
    (project / "models" / "a.sql").write_text(sql, encoding="utf-8")


def _end_of_output(project, capsys, command):
    assert run(project, *command) == 0
    return capsys.readouterr().out


@pytest.mark.parametrize(
    "command",
    [["migrate", "--target", "duckdb", "--dry-run"], ["coexist", "--dry-run"], ["diff", "--out", "{out}"]],
    ids=["migrate", "coexist", "diff"],
)
def test_what_is_left_ends_the_output(bigquery_project, capsys, command):
    """A green check alone reads as a success, whatever the report says."""
    _model(bigquery_project, "select\n  date_trunc(d, week(friday)),\n  round(a / b, 2)\nfrom t\n")

    command = [part.replace("{out}", str(bigquery_project / "d.md")) for part in command]

    out = _end_of_output(bigquery_project, capsys, command)
    tail = " ".join(out[out.index("to do by hand") - 20 :].split())

    assert "1 to do by hand" in tail and "models/a.sql:2 DATE_TRUNC(...)" in tail
    assert "1 to check" in tail and "models/a.sql:3 ROUND(...)" in tail
    assert "--report" in tail


def test_nothing_left_is_said(bigquery_project, capsys):
    _model(bigquery_project, "select if(a, b, c) from t\n")

    out = _end_of_output(bigquery_project, capsys, ["migrate", "--target", "duckdb", "--dry-run"])

    assert "Nothing left to do by hand or to check." in out
