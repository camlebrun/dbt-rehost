from __future__ import annotations

from dbt_portable import cli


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


class _StubProber:
    def __init__(self, config):
        self.config = config

    def get_pair(self, source_dialect, target_dialect, force=False):
        types = {"string": "text", "int64": "bigint", "date": "date", "timestamp": "timestamp"}
        return types, types

    def get(self, dialect, force=False):
        return {}

    def confidence(self, dialect):
        return {"string": "compile-verified"}


def test_cmd_analyze_end_to_end(tmp_path, monkeypatch):
    make_project(tmp_path, outputs={"dev": {"type": "duckdb"}})
    (tmp_path / "models").mkdir()
    (tmp_path / "macros").mkdir()
    (tmp_path / "models" / "a.sql").write_text("select cast(x as string) as y\n", encoding="utf-8")
    config = cli.load_project_config(tmp_path)

    monkeypatch.setattr("dbt_portable.scanner.TypeProber", lambda config: _StubProber(config))
    out = tmp_path / "docs" / "report.md"
    exit_code = cli.cmd_analyze(config, out, None, "duckdb", True, "bigquery")
    assert exit_code == 0
    assert out.exists()
    assert "cast(... as string)" in out.read_text(encoding="utf-8")


def test_cmd_fix_end_to_end_writes_when_apply(tmp_path, monkeypatch):
    make_project(tmp_path, outputs={"dev": {"type": "duckdb"}})
    (tmp_path / "models").mkdir()
    (tmp_path / "macros").mkdir()
    model = tmp_path / "models" / "a.sql"
    model.write_text("select cast(x as string) as y\n", encoding="utf-8")
    config = cli.load_project_config(tmp_path)

    monkeypatch.setattr("dbt_portable.scanner.TypeProber", lambda config: _StubProber(config))
    exit_code = cli.cmd_fix(config, apply=True, paths=None, target="duckdb", hybrid=True, dialect_input="bigquery")
    assert exit_code == 0
    assert "dbt.safe_cast" in model.read_text(encoding="utf-8")


def test_cmd_fix_dry_run_does_not_write(tmp_path, monkeypatch):
    make_project(tmp_path, outputs={"dev": {"type": "duckdb"}})
    (tmp_path / "models").mkdir()
    (tmp_path / "macros").mkdir()
    model = tmp_path / "models" / "a.sql"
    original = "select cast(x as string) as y\n"
    model.write_text(original, encoding="utf-8")
    config = cli.load_project_config(tmp_path)

    monkeypatch.setattr("dbt_portable.scanner.TypeProber", lambda config: _StubProber(config))
    exit_code = cli.cmd_fix(config, apply=False, paths=None, target="duckdb", hybrid=True, dialect_input="bigquery")
    assert exit_code == 0
    assert model.read_text(encoding="utf-8") == original
