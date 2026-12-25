"""Shared machinery for TypeProber/FunctionProber: a JSON cache keyed by
`(dialect [+ connector], adapter package version)`, and a compile-and-read
helper for writing a throwaway probe model and reading back its compiled
output. Both probers resolve their mapping by compiling, never by a
hand-authored table (see docs/arbitration.md).
Dialect -> profile target name resolution lives in project.py (ProjectConfig),
since it depends on the target project's own profiles.yml, not a constant.
"""

from __future__ import annotations

import json
import os
import shutil

# No shell=True anywhere in this module — list-args subprocess.run (used
# below) is the safe form bandit itself recommends over shell invocation.
import subprocess  # nosec B404
import tempfile
from abc import ABC, abstractmethod
from collections.abc import Iterable
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, NamedTuple

import yaml

from dbt_portable.constants import CONFIDENCE_COMPILE, CONFIDENCE_RUN
from dbt_portable.project import ProjectConfig


def _adapter_version(dialect: str) -> str:
    for dist_name in (f"dbt-{dialect}", dialect):
        try:
            return version(dist_name)
        except PackageNotFoundError:
            continue
    return "unknown"


class Probe(NamedTuple):
    #: The compiled SQL.
    sql: str
    #: The name of every macro dbt knew: its own, the adapter's and the project's.
    macros: frozenset[str] = frozenset()


def run_dbt(
    config: ProjectConfig, folder: Path, dialect: str, command: list[str], timeout: float | None = None
) -> subprocess.CompletedProcess[str]:
    """Runs dbt on `dialect` in `folder`, a temporary project, with the user's profile."""
    # No shell=True, args are a fixed list (not a shell string built from
    # untrusted input) — the target name comes from
    # ProjectConfig.resolve_target_name (validated against profiles.yml,
    # not raw CLI/user text) and `command` only holds this package's own
    # constants. "dbt" is deliberately resolved via PATH, not a hardcoded
    # absolute path, so this respects whichever venv/adapter set is currently active.
    return subprocess.run(  # nosec B603 B607
        [
            *("dbt", *command, "--target", config.resolve_target_name(dialect), "--project-dir", str(folder)),
            *("--profiles-dir", str(config.profiles_dir or config.project_dir)),
            *("--target-path", str(folder / "target"), "--log-path", str(folder / "logs")),
        ],
        cwd=folder,
        # With its usage statistics, dbt writes a `.user.yml` next to the profile.
        env={**os.environ, "DBT_SEND_ANONYMOUS_USAGE_STATS": "false", "DBT_USE_COLORS": "false", "DBT_LOG_FORMAT": "text"},
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _probe_project(config: ProjectConfig, folder: Path) -> None:
    """A dbt project with the macros of the user's, since they may replace dbt's, and none of its models,
    sources or seeds: dbt parses them all before it compiles one, and the target may refuse any of them."""
    path = config.project_dir / "dbt_project.yml"
    project: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    name = project.get("name", "dbt_portable_probe")
    settings: dict[str, Any] = {
        "name": name,
        "version": "1.0.0",
        "profile": config.profile_name,
        "vars": project.get("vars") or {},
        "macro-paths": [str(config.project_dir / p) for p in project.get("macro-paths") or ["macros"]],
    }
    dispatch = [d for d in project.get("dispatch") or [] if d.get("macro_namespace") == "dbt"]
    if dispatch:
        settings["dispatch"] = dispatch
    if any(set(d.get("search_order") or []) - {name, "dbt"} for d in dispatch):
        # A package replaces macros of dbt. dbt wants the declared packages to be the installed ones.
        installed = project.get("packages-install-path") or "dbt_packages"
        settings["packages-install-path"] = str(config.project_dir / installed)
        for declared in ("packages.yml", "dependencies.yml"):
            if (config.project_dir / declared).exists():
                shutil.copy(config.project_dir / declared, folder / declared)
    (folder / "dbt_project.yml").write_text(yaml.safe_dump(settings), encoding="utf-8")
    (folder / "models").mkdir()


def compile_probe(config: ProjectConfig, filename_stem: str, content: str, dialect: str, error_label: str) -> Probe:
    """Compile `content` as a model on `dialect`, in a temporary project (dbt Core only, no `dbt run`/`dbt show`,
    no warehouse connection). Nothing is written in the user's project.

    `--no-populate-cache` skips dbt-core's relation-cache warm-up, which is what
    actually opens a connection at startup for network-backed adapters (Trino,
    Snowflake, ...) — the probe model is always a literal `select` with no
    `ref()`/`source()`, so there's never anything for that cache to resolve. Without
    this flag, probing a network dialect fails with a connection error even though
    the compile itself needs no warehouse access."""
    target_name = config.resolve_target_name(dialect)
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        _probe_project(config, folder)
        (folder / "models" / f"{filename_stem}.sql").write_text(content, encoding="utf-8")
        result = run_dbt(config, folder, dialect, ["compile", "--select", filename_stem, "--no-populate-cache"])
        if result.returncode != 0:
            raise RuntimeError(
                f"`dbt compile --target {target_name}` (dialect '{dialect}') failed while probing "
                f"{error_label}:\n{result.stdout}\n{result.stderr}"
            )
        compiled_matches = list((folder / "target" / "compiled").rglob(f"{filename_stem}.sql"))
        if not compiled_matches:
            raise RuntimeError(f"Probe model compiled but no output found under target/compiled/ for {dialect}")
        manifest = folder / "target" / "manifest.json"
        macros = json.loads(manifest.read_text(encoding="utf-8"))["macros"].values() if manifest.exists() else ()
        return Probe(compiled_matches[0].read_text(encoding="utf-8"), frozenset(m["name"] for m in macros))


def macro_implementations(known: frozenset[str], dialect: str, macros: Iterable[str]) -> dict[str, str]:
    """Which implementation `adapter.dispatch()` picks for each dbt macro, among those `known` to the compile
    that just ran: `<adapter>__<macro>`, or the `default__<macro>` fallback, which can compile and still not
    suit the adapter."""
    found = {}
    for macro in macros:
        for candidate in (f"{dialect}__{macro}", f"default__{macro}"):
            if candidate in known:
                found[macro] = candidate
                break
    return found


class Prober(ABC):
    """Cache-then-probe base for TypeProber/FunctionProber: load a JSON cache
    keyed by dialect (or `dialect:connector` — see `ProjectConfig.cache_key` —
    for dialects like Trino where the connector changes what's probed), return
    the cached entry if the adapter package version fingerprint still matches,
    otherwise call `_probe(dialect)` and write back. `get_pair` shares one
    cache load across both dialects — the "double run" (one `_probe` call per
    dialect) is real, redundant cache I/O isn't.

    Each entry also stores a `confidence` tier per probed name, next to the
    mapping rather than inside it. Everything starts `compile-verified`;
    `record_run_verified` is the only way up.
    """

    #: JSON key each entry's probed result is stored under (e.g. "types"/"functions").
    result_key: str

    def __init__(self, config: ProjectConfig, cache_path: Path) -> None:
        self.config = config
        self.cache_path = cache_path

    @abstractmethod
    def _probe(self, dialect: str) -> dict: ...

    def _initial_confidence(self, dialect: str, name: str) -> str:
        return CONFIDENCE_COMPILE

    def _load_cache(self) -> dict:
        if not self.cache_path.exists():
            return {}
        return json.loads(self.cache_path.read_text(encoding="utf-8"))

    def _save_cache(self, cache: dict) -> None:
        self.cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def get(self, dialect: str, force: bool = False) -> dict:
        return self._get(dialect, self._load_cache(), force)

    def _get(self, dialect: str, cache: dict, force: bool) -> dict:
        cache_key = self.config.cache_key(dialect)
        current_version = _adapter_version(dialect)
        entry: dict = cache.get(cache_key) or {}
        # An entry without `confidence` predates the tiering: re-probe it, never
        # guess a tier for it.
        is_current = entry.get("adapter_version") == current_version and "confidence" in entry
        if is_current and not force:
            return entry[self.result_key]

        result = self._probe(dialect)
        previous: dict = entry if is_current else {self.result_key: {}, "confidence": {}}
        cache[cache_key] = {
            "adapter_version": current_version,
            "confidence": {
                # Execution evidence survives a forced re-probe only if the same
                # adapter version still renders exactly the same thing.
                name: previous["confidence"].get(name, self._initial_confidence(dialect, name))
                if previous[self.result_key].get(name) == value
                else self._initial_confidence(dialect, name)
                for name, value in result.items()
            },
            self.result_key: result,
        }
        self._save_cache(cache)
        return result

    def confidence(self, dialect: str) -> dict[str, str]:
        """Confidence tier per probed name for `dialect` (probes it if needed)."""
        cache = self._load_cache()
        self._get(dialect, cache, force=False)
        return cache[self.config.cache_key(dialect)]["confidence"]

    def record_run_verified(self, dialect: str, names: Iterable[str]) -> None:
        """Mark `names` as confirmed by real execution on `dialect`. Call this only
        after a `dbt show`/`dbt run` checked the actual value, not just a compile."""
        names = list(names)
        cache = self._load_cache()
        result = self._get(dialect, cache, force=False)
        unknown = sorted(set(names) - set(result))
        if unknown:
            raise ValueError(f"Not probed for dialect '{dialect}': {', '.join(unknown)}")
        cache[self.config.cache_key(dialect)]["confidence"].update(dict.fromkeys(names, CONFIDENCE_RUN))
        self._save_cache(cache)

    def get_pair(self, source_dialect: str, target_dialect: str, force: bool = False) -> tuple[dict, dict]:
        cache = self._load_cache()
        return self._get(source_dialect, cache, force), self._get(target_dialect, cache, force)
