from __future__ import annotations

import subprocess

import pytest

from dbt_portable.probe_base import Prober, _adapter_version, compile_probe
from dbt_portable.project import ProjectConfig, ProjectConfigError


class _CountingProber(Prober):
    result_key = "value"

    def __init__(self, config, cache_path):
        super().__init__(config, cache_path)
        self.probe_calls: list[str] = []

    def _probe(self, dialect: str) -> dict:
        self.probe_calls.append(dialect)
        return {"dialect": dialect}


def _config(tmp_path, connectors=None):
    return ProjectConfig(
        project_dir=tmp_path,
        profile_name="p",
        profile_outputs={"dev": {"type": "duckdb"}, "prod": {"type": "trino"}},
        connectors=connectors or {},
    )


def test_adapter_version_unknown_for_nonexistent_dialect():
    assert _adapter_version("not-a-real-dialect-xyz") == "unknown"


def test_prober_probes_once_then_caches(tmp_path, monkeypatch):
    monkeypatch.setattr("dbt_portable.probe_base._adapter_version", lambda dialect: "1.0.0")
    cache_path = tmp_path / "cache.json"
    prober = _CountingProber(_config(tmp_path), cache_path)

    result1 = prober.get("duckdb")
    result2 = prober.get("duckdb")

    assert result1 == result2 == {"dialect": "duckdb"}
    assert prober.probe_calls == ["duckdb"]
    assert cache_path.exists()


def test_prober_force_reprobes(tmp_path, monkeypatch):
    monkeypatch.setattr("dbt_portable.probe_base._adapter_version", lambda dialect: "1.0.0")
    prober = _CountingProber(_config(tmp_path), tmp_path / "cache.json")
    prober.get("duckdb")
    prober.get("duckdb", force=True)
    assert prober.probe_calls == ["duckdb", "duckdb"]


def test_prober_reprobes_when_adapter_version_changes(tmp_path, monkeypatch):
    calls = {"v": "1.0.0"}
    monkeypatch.setattr("dbt_portable.probe_base._adapter_version", lambda dialect: calls["v"])
    prober = _CountingProber(_config(tmp_path), tmp_path / "cache.json")
    prober.get("duckdb")
    calls["v"] = "2.0.0"
    prober.get("duckdb")
    assert prober.probe_calls == ["duckdb", "duckdb"]


def test_prober_get_pair_shares_cache_load(tmp_path, monkeypatch):
    monkeypatch.setattr("dbt_portable.probe_base._adapter_version", lambda dialect: "1.0.0")
    prober = _CountingProber(_config(tmp_path, connectors={"trino": "iceberg"}), tmp_path / "cache.json")
    a, b = prober.get_pair("duckdb", "trino")
    assert prober.probe_calls == ["duckdb", "trino"]


def test_prober_cache_key_includes_connector_for_trino(tmp_path, monkeypatch):
    monkeypatch.setattr("dbt_portable.probe_base._adapter_version", lambda dialect: "1.0.0")
    cache_path = tmp_path / "cache.json"
    prober = _CountingProber(_config(tmp_path, connectors={"trino": "iceberg"}), cache_path)
    prober.get("trino")
    cache = cache_path.read_text(encoding="utf-8")
    assert "trino:iceberg" in cache


def test_prober_trino_without_connector_raises(tmp_path, monkeypatch):
    monkeypatch.setattr("dbt_portable.probe_base._adapter_version", lambda dialect: "1.0.0")
    prober = _CountingProber(_config(tmp_path), tmp_path / "cache.json")
    with pytest.raises(ProjectConfigError, match="requires a connector"):
        prober.get("trino")


def test_compile_probe_writes_and_cleans_up_probe_file(tmp_path, monkeypatch):
    (tmp_path / "models").mkdir()
    (tmp_path / "target" / "compiled").mkdir(parents=True)
    compiled_output = tmp_path / "target" / "compiled" / "probe.sql"
    compiled_output.write_text("select 1 as x", encoding="utf-8")

    def _fake_run(cmd, cwd, capture_output, text):
        # simulate dbt compile succeeding without actually invoking dbt
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", _fake_run)
    config = _config(tmp_path)
    result = compile_probe(config, "probe", "select 1", "duckdb", error_label="test")
    assert result == "select 1 as x"
    assert not (tmp_path / "models" / "probe.sql").exists()


def test_compile_probe_raises_on_dbt_failure(tmp_path, monkeypatch):
    (tmp_path / "models").mkdir()

    def _fake_run(cmd, cwd, capture_output, text):
        return subprocess.CompletedProcess(cmd, returncode=1, stdout="out", stderr="err")

    monkeypatch.setattr(subprocess, "run", _fake_run)
    config = _config(tmp_path)
    with pytest.raises(RuntimeError, match="dbt compile"):
        compile_probe(config, "probe", "select 1", "duckdb", error_label="test")
    assert not (tmp_path / "models" / "probe.sql").exists()


@pytest.mark.parametrize("dialect", ["bigquery", "snowflake", "trino", "duckdb", "postgres", "clickhouse"])
def test_compile_probe_always_skips_cache_population(tmp_path, monkeypatch, dialect):
    (tmp_path / "models").mkdir()
    compiled = tmp_path / "target" / "compiled"
    compiled.mkdir(parents=True)
    (compiled / "probe.sql").write_text("select 1", encoding="utf-8")
    commands: list[list[str]] = []

    def _fake_run(cmd, **kwargs):
        commands.append(cmd)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", _fake_run)
    config = ProjectConfig(project_dir=tmp_path, profile_name="p", profile_outputs={"dev": {"type": dialect}})
    compile_probe(config, "probe", "select 1", dialect, error_label="test")
    assert "--no-populate-cache" in commands[0]


def _versioned_prober(tmp_path, monkeypatch, versions=None):
    versions = versions or {"v": "1.0.0"}
    monkeypatch.setattr("dbt_portable.probe_base._adapter_version", lambda dialect: versions["v"])
    return _CountingProber(_config(tmp_path), tmp_path / "cache.json")


def test_confidence_defaults_to_compile_verified(tmp_path, monkeypatch):
    prober = _versioned_prober(tmp_path, monkeypatch)
    assert prober.confidence("duckdb") == {"dialect": "compile-verified"}


def test_run_verified_is_kept_by_an_identical_reprobe(tmp_path, monkeypatch):
    prober = _versioned_prober(tmp_path, monkeypatch)
    prober.record_run_verified("duckdb", ["dialect"])
    prober.get("duckdb", force=True)
    assert prober.confidence("duckdb") == {"dialect": "run-verified"}


def test_run_verified_is_lost_when_adapter_version_changes(tmp_path, monkeypatch):
    versions = {"v": "1.0.0"}
    prober = _versioned_prober(tmp_path, monkeypatch, versions)
    prober.record_run_verified("duckdb", ["dialect"])
    versions["v"] = "2.0.0"
    assert prober.confidence("duckdb") == {"dialect": "compile-verified"}


def test_run_verified_is_lost_when_rendered_value_changes(tmp_path, monkeypatch):
    prober = _versioned_prober(tmp_path, monkeypatch)
    prober.record_run_verified("duckdb", ["dialect"])
    monkeypatch.setattr(prober, "_probe", lambda dialect: {"dialect": "something else"})
    prober.get("duckdb", force=True)
    assert prober.confidence("duckdb") == {"dialect": "compile-verified"}


def test_record_run_verified_rejects_unprobed_name(tmp_path, monkeypatch):
    prober = _versioned_prober(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="nope"):
        prober.record_run_verified("duckdb", ["nope"])


def test_entry_without_confidence_is_reprobed(tmp_path, monkeypatch):
    prober = _versioned_prober(tmp_path, monkeypatch)
    prober.cache_path.write_text('{"duckdb": {"adapter_version": "1.0.0", "value": {"dialect": "old"}}}', encoding="utf-8")
    assert prober.get("duckdb") == {"dialect": "duckdb"}
    assert prober.probe_calls == ["duckdb"]
