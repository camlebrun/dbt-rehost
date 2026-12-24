from __future__ import annotations

from dbt_portable.function_probe import FunctionProber, _sqlglot_transpile
from dbt_portable.probe_base import Probe
from dbt_portable.project import ProjectConfig


def _config(tmp_path):
    return ProjectConfig(project_dir=tmp_path, profile_name="p", profile_outputs={"dev": {"type": "duckdb"}})


def test_sqlglot_transpile_returns_transpiled_sql():
    result = _sqlglot_transpile("SELECT CURRENT_TIMESTAMP()", "duckdb")
    assert "CURRENT_TIMESTAMP" in result.upper()


def test_sqlglot_transpile_failure_is_captured_not_raised():
    result = _sqlglot_transpile("not valid sql at all (((", "duckdb")
    assert "sqlglot transpile failed" in result


def test_function_prober_extract_columns_and_keywords(tmp_path, monkeypatch):
    from dbt_portable.function_probe import FUNCTION_CANDIDATES, KEYWORD_CANDIDATES

    def _fake_compile_probe(config, filename_stem, content, dialect, error_label):
        keyword_lines = "\n".join(
            f"/* KEYWORD_START:{name} */\nRENDERED_{name.upper()}\n/* KEYWORD_END:{name} */"
            for name in KEYWORD_CANDIDATES
        )
        columns = ",\n    ".join(f"RENDERED_{name.upper()} as {name}_col" for name in FUNCTION_CANDIDATES)
        return Probe(f"{keyword_lines}\n\nselect\n    {columns}\n")

    monkeypatch.setattr("dbt_portable.function_probe.compile_probe", _fake_compile_probe)
    prober = FunctionProber(_config(tmp_path), cache_path=tmp_path / "cache.json")
    result = prober._probe("duckdb")

    for name in FUNCTION_CANDIDATES:
        assert result[name]["dbt_macro"] == f"RENDERED_{name.upper()}"
    for name in KEYWORD_CANDIDATES:
        assert result[name]["dbt_macro"] == f"RENDERED_{name.upper()}"
    # sqlglot cross-check is populated for every SQLGLOT_NATIVE_EQUIVALENTS entry
    assert "sqlglot" in result["hash"]
