from __future__ import annotations

from pathlib import Path

import pytest

from dbt_portable.project import (
    ProjectConfigError,
    load_project_config,
    resolve_project_dir,
)


def test_resolve_project_dir_defaults_to_cwd(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert resolve_project_dir(None) == tmp_path.resolve()


def test_resolve_project_dir_explicit_path(tmp_path):
    assert resolve_project_dir(str(tmp_path)) == tmp_path.resolve()


def test_load_project_config_missing_dbt_project_yml(tmp_path):
    with pytest.raises(ProjectConfigError, match="No dbt_project.yml found"):
        load_project_config(tmp_path)


def test_load_project_config_missing_profiles_yml(tmp_path, monkeypatch):
    # Isolate from this machine's real ~/.dbt/profiles.yml and any
    # DBT_PROFILES_DIR set in the test runner's environment — otherwise
    # profiles.yml discovery correctly falls through to it (working as
    # designed) and this test would flake depending on who runs it.
    monkeypatch.delenv("DBT_PROFILES_DIR", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "fake_home")
    (tmp_path / "dbt_project.yml").write_text("name: x\nversion: '1.0.0'\nprofile: p\n", encoding="utf-8")
    with pytest.raises(ProjectConfigError, match="No profiles.yml found"):
        load_project_config(tmp_path)


def test_load_project_config_missing_profile_key(tmp_path):
    (tmp_path / "dbt_project.yml").write_text("name: x\nversion: '1.0.0'\n", encoding="utf-8")
    with pytest.raises(ProjectConfigError, match="no top-level `profile:` key"):
        load_project_config(tmp_path)


def test_load_project_config_profile_not_in_profiles_yml(tmp_path, make_project):
    make_project(profile_name="declared_profile")
    (tmp_path / "dbt_project.yml").write_text(
        "name: x\nversion: '1.0.0'\nprofile: other_profile\n", encoding="utf-8"
    )
    with pytest.raises(ProjectConfigError, match="no profile named 'other_profile'"):
        load_project_config(tmp_path)


def test_dialects_resolves_by_type_not_output_name(make_project, tmp_path):
    make_project(outputs={"prod": {"type": "bigquery"}, "local": {"type": "duckdb"}})
    config = load_project_config(tmp_path)
    assert config.dialects() == ["bigquery", "duckdb"]


def test_resolve_target_name_matches_by_type(make_project, tmp_path):
    make_project(outputs={"prod": {"type": "bigquery"}})
    config = load_project_config(tmp_path)
    assert config.resolve_target_name("bigquery") == "prod"


def test_resolve_target_name_unknown_dialect_raises(make_project, tmp_path):
    make_project(outputs={"dev": {"type": "duckdb"}})
    config = load_project_config(tmp_path)
    with pytest.raises(ProjectConfigError, match="No profiles.yml output has type 'snowflake'"):
        config.resolve_target_name("snowflake")


def test_open_dialect_registry_accepts_unverified_dialect(make_project, tmp_path):
    """Dialects outside the five initially-verified ones (bigquery, snowflake,
    trino, duckdb, postgres) must still resolve — the registry isn't a fixed
    list."""
    make_project(outputs={"dev": {"type": "redshift"}})
    config = load_project_config(tmp_path)
    assert config.dialects() == ["redshift"]
    assert config.resolve_target_name("redshift") == "dev"


def test_trino_without_connector_raises(make_project, tmp_path):
    make_project(outputs={"dev": {"type": "trino"}})
    config = load_project_config(tmp_path)
    with pytest.raises(ProjectConfigError, match="requires a connector"):
        config.require_connector("trino")


def test_trino_with_connector_resolves(make_project, tmp_path):
    make_project(outputs={"dev": {"type": "trino"}}, connectors={"trino": "iceberg"})
    config = load_project_config(tmp_path)
    assert config.require_connector("trino") == "iceberg"


def test_cache_key_includes_connector_for_trino(make_project, tmp_path):
    make_project(outputs={"dev": {"type": "trino"}}, connectors={"trino": "iceberg"})
    config = load_project_config(tmp_path)
    assert config.cache_key("trino") == "trino:iceberg"


def test_cache_key_distinguishes_different_connectors(make_project, tmp_path):
    dir_a = tmp_path / "a"
    dir_b = tmp_path / "b"
    dir_a.mkdir()
    dir_b.mkdir()
    make_project(outputs={"dev": {"type": "trino"}}, connectors={"trino": "iceberg"}, project_dir=dir_a)
    make_project(outputs={"dev": {"type": "trino"}}, connectors={"trino": "hive"}, project_dir=dir_b)
    config_a = load_project_config(dir_a)
    config_b = load_project_config(dir_b)
    assert config_a.cache_key("trino") != config_b.cache_key("trino")


def test_cache_key_plain_for_non_connector_dialect(make_project, tmp_path):
    make_project(outputs={"dev": {"type": "duckdb"}})
    config = load_project_config(tmp_path)
    assert config.cache_key("duckdb") == "duckdb"


def test_profiles_yml_discovery_prefers_project_dir_over_dbt_profiles_dir(tmp_path, monkeypatch):
    profiles_dir = tmp_path / "elsewhere"
    profiles_dir.mkdir()
    project_dir = tmp_path / "proj"
    project_dir.mkdir()

    (project_dir / "dbt_project.yml").write_text("name: x\nversion: '1.0.0'\nprofile: p\n", encoding="utf-8")
    (project_dir / "profiles.yml").write_text(
        "p:\n  target: dev\n  outputs:\n    dev:\n      type: duckdb\n", encoding="utf-8"
    )
    (profiles_dir / "profiles.yml").write_text(
        "p:\n  target: dev\n  outputs:\n    dev:\n      type: bigquery\n", encoding="utf-8"
    )
    monkeypatch.setenv("DBT_PROFILES_DIR", str(profiles_dir))

    config = load_project_config(project_dir)
    assert config.dialects() == ["duckdb"]


def test_profiles_yml_discovery_falls_back_to_dbt_profiles_dir(tmp_path, monkeypatch):
    profiles_dir = tmp_path / "elsewhere"
    profiles_dir.mkdir()
    project_dir = tmp_path / "proj"
    project_dir.mkdir()

    (project_dir / "dbt_project.yml").write_text("name: x\nversion: '1.0.0'\nprofile: p\n", encoding="utf-8")
    (profiles_dir / "profiles.yml").write_text(
        "p:\n  target: dev\n  outputs:\n    dev:\n      type: bigquery\n", encoding="utf-8"
    )
    monkeypatch.setenv("DBT_PROFILES_DIR", str(profiles_dir))

    config = load_project_config(project_dir)
    assert config.dialects() == ["bigquery"]
