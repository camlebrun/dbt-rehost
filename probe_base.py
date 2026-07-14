"""Shared machinery for TypeProber/FunctionProber: resolving a dialect to a
concrete `dbt compile --target <name>`, a JSON cache keyed by `(dialect,
adapter package version)`, and a compile-and-read helper for writing a
throwaway probe model and reading back its compiled output. Both probers
resolve their mapping by compiling, never by a hand-authored table — see
openspec/changes/duckdb-contract-type-portability/adr-type-mapping-strategy.md.
"""

from __future__ import annotations

import json
import subprocess
from abc import ABC, abstractmethod
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import yaml

from scripts.cross_database_portability.constants import REPO_ROOT

# `--target <dialect>` in this CLI means an adapter *type* (`duckdb`, `bigquery`,
# `trino`, ...) — matching the `target.type == '<dialect>'` ternary convention
# already used throughout this repo's fixed SQL/YAML. But `dbt compile --target`
# needs a *named* profile output (profiles.yml's `outputs.<name>`), and this
# project's profile names (`dev`/`prod` for bigquery, `duckdb`/`local`/`scaleway`
# for duckdb) don't match their dialect 1:1. So probing resolves dialect -> a
# concrete profile target name by reading profiles.yml, rather than assuming the
# dialect string is itself a valid `--target` value.
PROFILES_PATH = REPO_ROOT / "profiles.yml"
PROFILE_NAME = "dbt_fuel_project"


@lru_cache(maxsize=None)
def _profile_outputs() -> dict[str, dict]:
    profile = yaml.safe_load(PROFILES_PATH.read_text(encoding="utf-8"))
    return profile[PROFILE_NAME]["outputs"]


def resolve_target_name(dialect: str) -> str:
    """First profiles.yml output whose `type:` matches `dialect` — the concrete
    `--target <name>` to pass to `dbt compile` for this adapter dialect."""
    for name, output in _profile_outputs().items():
        if output.get("type") == dialect:
            return name
    raise ValueError(
        f"No profiles.yml output has type '{dialect}'. Available: "
        f"{sorted({o.get('type') for o in _profile_outputs().values()})}"
    )


def _adapter_version(dialect: str) -> str:
    for dist_name in (f"dbt-{dialect}", dialect):
        try:
            return version(dist_name)
        except PackageNotFoundError:
            continue
    return "unknown"


def compile_probe(repo_root: Path, filename_stem: str, content: str, dialect: str, error_label: str) -> str:
    """Write `content` to `models/<filename_stem>.sql`, run `dbt compile --target
    <name>` for `dialect` (dbt Core only, no `dbt run`/`dbt show`, no warehouse
    connection), return the compiled SQL, and always clean up the probe file
    regardless of outcome.

    `--no-populate-cache` skips dbt-core's relation-cache warm-up, which is what
    actually opens a connection at startup for network-backed adapters (Trino,
    Snowflake, ...) — the probe model is always a literal `select` with no
    `ref()`/`source()`, so there's never anything for that cache to resolve. Without
    this flag, probing a network dialect fails with a connection error even though
    the compile itself needs no warehouse access (see
    openspec/changes/trino-probe-without-server/design.md)."""
    target_name = resolve_target_name(dialect)
    probe_path = repo_root / "models" / f"{filename_stem}.sql"
    probe_path.write_text(content, encoding="utf-8")
    try:
        result = subprocess.run(
            ["dbt", "compile", "--target", target_name, "--select", filename_stem, "--no-populate-cache"],
            cwd=repo_root,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"`dbt compile --target {target_name}` (dialect '{dialect}') failed while probing "
                f"{error_label}:\n{result.stdout}\n{result.stderr}"
            )
        compiled_matches = list((repo_root / "target" / "compiled").rglob(f"{filename_stem}.sql"))
        if not compiled_matches:
            raise RuntimeError(f"Probe model compiled but no output found under target/compiled/ for {dialect}")
        return compiled_matches[0].read_text(encoding="utf-8")
    finally:
        probe_path.unlink(missing_ok=True)


class Prober(ABC):
    """Cache-then-probe base for TypeProber/FunctionProber: load a JSON cache
    keyed by dialect, return the cached entry if the adapter package version
    fingerprint still matches, otherwise call `_probe(dialect)` and write back.
    `get_pair` shares one cache load across both dialects — the "double run"
    (one `_probe` call per dialect) is real, redundant cache I/O isn't.
    """

    #: JSON key each entry's probed result is stored under (e.g. "types"/"functions").
    result_key: str

    def __init__(self, repo_root: Path, cache_path: Path) -> None:
        self.repo_root = repo_root
        self.cache_path = cache_path

    @abstractmethod
    def _probe(self, dialect: str) -> dict: ...

    def _load_cache(self) -> dict:
        if not self.cache_path.exists():
            return {}
        return json.loads(self.cache_path.read_text(encoding="utf-8"))

    def _save_cache(self, cache: dict) -> None:
        self.cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def get(self, dialect: str, force: bool = False) -> dict:
        return self._get(dialect, self._load_cache(), force)

    def _get(self, dialect: str, cache: dict, force: bool) -> dict:
        current_version = _adapter_version(dialect)
        entry = cache.get(dialect)
        if not force and entry and entry.get("adapter_version") == current_version:
            return entry[self.result_key]

        result = self._probe(dialect)
        cache[dialect] = {"adapter_version": current_version, self.result_key: result}
        self._save_cache(cache)
        return result

    def get_pair(self, source_dialect: str, target_dialect: str, force: bool = False) -> tuple[dict, dict]:
        cache = self._load_cache()
        return self._get(source_dialect, cache, force), self._get(target_dialect, cache, force)
