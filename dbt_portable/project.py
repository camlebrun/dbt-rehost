"""Resolves the target dbt project's root, profile, and per-dialect connector
config from `--project-dir` plus the project's own `dbt_project.yml`/
`profiles.yml` — replacing the hardcoded `PROFILE_NAME`/`REPO_ROOT`/
`PROFILES_PATH` constants this tool was born with (see
openspec/specs/dialect-config/spec.md). None of this is a fixed list of
dialects: any `type:` a project's `profiles.yml` declares is usable.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

#: Dialects that require an explicit `connector` (profiles.yml `type:` alone is
#: ambiguous about what's underneath) — currently just Trino (Iceberg/Hive/...).
#: Not a gate on which dialects are usable overall (see `resolve_target_name`),
#: only on which ones need one extra piece of config before they're safe to probe.
DIALECTS_REQUIRING_CONNECTOR = {"trino"}

#: Tool-specific config file (dialects in scope, per-dialect connector) —
#: deliberately not stuffed into profiles.yml, which is dbt's own schema.
CONFIG_FILENAME = "dbt_portable.yml"


class ProjectConfigError(Exception):
    """A project's dbt_project.yml/profiles.yml/dbt_portable.yml couldn't be
    resolved into usable configuration — always raised with an actionable
    message, never a bare KeyError/FileNotFoundError."""


@dataclass(frozen=True)
class ProjectConfig:
    project_dir: Path
    profile_name: str
    profile_outputs: dict[str, dict]
    connectors: dict[str, str] = field(default_factory=dict)
    #: Python files registering the project's own rules (see registry.py).
    rule_files: tuple[Path, ...] = ()
    #: Where profiles.yml was found. None when the configuration wasn't loaded from files.
    profiles_dir: Path | None = None

    def resolve_target_name(self, dialect: str) -> str:
        """First profiles.yml output whose `type:` matches `dialect` — the
        concrete `--target <name>` to pass to `dbt compile`. Matches by type,
        never by assuming the output *name* equals the dialect string."""
        for name, output in self.profile_outputs.items():
            if output.get("type") == dialect:
                return name
        available = {t for o in self.profile_outputs.values() if isinstance(t := o.get("type"), str)}
        raise ProjectConfigError(f"No profiles.yml output has type '{dialect}'. Available: {sorted(available)}")

    def dialects(self) -> list[str]:
        """Every dialect resolvable for this project — i.e. every profiles.yml
        output's `type:`, not a hardcoded five-dialect list."""
        types = {t for o in self.profile_outputs.values() if isinstance(t := o.get("type"), str)}
        return sorted(types)

    def connector_for(self, dialect: str) -> str | None:
        return self.connectors.get(dialect)

    def require_connector(self, dialect: str) -> str:
        """Trino (and any future dialect in DIALECTS_REQUIRING_CONNECTOR) is
        underspecified without a connector (Iceberg vs. Hive have different
        type/function support) — refuse to proceed rather than silently
        assume one."""
        connector = self.connector_for(dialect)
        if not connector:
            raise ProjectConfigError(
                f"Dialect '{dialect}' requires a connector (e.g. 'iceberg', 'hive') but none is configured. "
                f"Add it under `connectors.{dialect}:` in {CONFIG_FILENAME}, or run `dbt-portable init`."
            )
        return connector

    def cache_key(self, dialect: str) -> str:
        """The identity a Prober caches results under. Includes the connector
        for dialects where it affects what gets probed (Trino: Iceberg vs.
        Hive resolve different types/functions) — two profiles with the same
        adapter version but different connectors must never share a cache
        entry."""
        if dialect in DIALECTS_REQUIRING_CONNECTOR:
            return f"{dialect}:{self.require_connector(dialect)}"
        return dialect


def resolve_project_dir(raw: str | None) -> Path:
    return Path(raw).expanduser().resolve() if raw else Path.cwd()


def _read_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _find_profiles_yml(project_dir: Path) -> Path:
    """profiles.yml discovery relative to the resolved project directory
    first (this tool's own convention, matching how PROFILES_PATH used to be
    colocated with the project), then dbt's own standard locations
    (`DBT_PROFILES_DIR`, `~/.dbt/profiles.yml`) so a project keeping
    credentials out of the repo — the normal dbt setup — still resolves."""
    candidates = [project_dir / "profiles.yml"]
    profiles_dir_env = os.environ.get("DBT_PROFILES_DIR")
    if profiles_dir_env:
        candidates.append(Path(profiles_dir_env).expanduser() / "profiles.yml")
    candidates.append(Path.home() / ".dbt" / "profiles.yml")

    for candidate in candidates:
        if candidate.exists():
            return candidate
    searched = ", ".join(str(c) for c in candidates)
    raise ProjectConfigError(f"No profiles.yml found. Searched: {searched}")


def _rule_files(project_dir: Path, raw: object) -> tuple[Path, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise ProjectConfigError(f"`rules:` in {CONFIG_FILENAME} must be a list of Python file paths.")
    paths = tuple(project_dir / item for item in raw)
    for path in paths:
        if not path.is_file():
            raise ProjectConfigError(f"Rule file {path} (from `rules:` in {CONFIG_FILENAME}) does not exist.")
    return paths


def load_project_config(project_dir: Path) -> ProjectConfig:
    dbt_project_path = project_dir / "dbt_project.yml"
    if not dbt_project_path.exists():
        raise ProjectConfigError(
            f"No dbt_project.yml found at {project_dir}. Pass --project-dir to point at a dbt project."
        )
    dbt_project = _read_yaml(dbt_project_path)
    profile_name = dbt_project.get("profile")
    if not profile_name:
        raise ProjectConfigError(f"{dbt_project_path} has no top-level `profile:` key.")

    profiles_path = _find_profiles_yml(project_dir)
    profiles = _read_yaml(profiles_path)
    profile = profiles.get(profile_name)
    if profile is None:
        raise ProjectConfigError(f"{profiles_path} has no profile named '{profile_name}' (from {dbt_project_path}).")
    outputs = profile.get("outputs") or {}
    if not outputs:
        raise ProjectConfigError(f"Profile '{profile_name}' in {profiles_path} declares no `outputs:`.")

    connectors: dict[str, str] = {}
    rule_files: tuple[Path, ...] = ()
    config_path = project_dir / CONFIG_FILENAME
    if config_path.exists():
        tool_config = _read_yaml(config_path)
        connectors = tool_config.get("connectors") or {}
        rule_files = _rule_files(project_dir, tool_config.get("rules"))

    return ProjectConfig(
        project_dir=project_dir,
        profile_name=profile_name,
        profile_outputs=outputs,
        connectors=connectors,
        rule_files=rule_files,
        profiles_dir=profiles_path.parent,
    )
