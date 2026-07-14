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
