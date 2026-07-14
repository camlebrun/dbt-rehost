from __future__ import annotations

from pathlib import Path

import pytest
import yaml


@pytest.fixture
def make_project(tmp_path: Path):
    """Factory fixture: writes a minimal dbt_project.yml/profiles.yml pair
    under a fresh tmp_path directory and returns the project dir."""

    def _make(
        profile_name: str = "test_profile",
        outputs: dict | None = None,
        connectors: dict | None = None,
        project_dir: Path | None = None,
    ) -> Path:
        project_dir = project_dir or tmp_path
        outputs = outputs if outputs is not None else {"dev": {"type": "duckdb"}}

        (project_dir / "dbt_project.yml").write_text(
            yaml.safe_dump({"name": "test_project", "version": "1.0.0", "profile": profile_name}),
            encoding="utf-8",
        )
        (project_dir / "profiles.yml").write_text(
            yaml.safe_dump({profile_name: {"target": "dev", "outputs": outputs}}),
            encoding="utf-8",
        )
        if connectors is not None:
            (project_dir / "dbt_portable.yml").write_text(
                yaml.safe_dump({"connectors": connectors}), encoding="utf-8"
            )
        return project_dir

    return _make
