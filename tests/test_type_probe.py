from __future__ import annotations

from dbt_portable.probe_base import Probe
from dbt_portable.project import ProjectConfig
from dbt_portable.type_probe import TypeProber


def _config(tmp_path):
    return ProjectConfig(project_dir=tmp_path, profile_name="p", profile_outputs={"dev": {"type": "duckdb"}})


def test_type_prober_probe_extracts_all_candidates(tmp_path, monkeypatch):
    from dbt_portable.constants import CAST_TYPE_CANDIDATES

    def _fake_compile_probe(config, filename_stem, content, dialect, error_label):
        # Simulate dbt rendering every "cast(1 as {{ expr }}) as <name>_col" to a
        # concrete literal type, same shape TypeProber's regex expects back.
        rendered = content
        for name in CAST_TYPE_CANDIDATES:
            rendered = rendered.replace(f"{{{{ {CAST_TYPE_CANDIDATES[name]} }}}}", f"RENDERED_{name.upper()}")
        return Probe(rendered)

    monkeypatch.setattr("dbt_portable.type_probe.compile_probe", _fake_compile_probe)
    prober = TypeProber(_config(tmp_path), cache_path=tmp_path / "cache.json")
    result = prober._probe("duckdb")
    assert set(result.keys()) == set(CAST_TYPE_CANDIDATES.keys())
    assert result["int64"] == "RENDERED_INT64"
