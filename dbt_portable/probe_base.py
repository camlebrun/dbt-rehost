"""Shared machinery for TypeProber/FunctionProber: a JSON cache keyed by
`(dialect [+ connector], adapter package version)`, and a compile-and-read
helper for writing a throwaway probe model and reading back its compiled
output. Both probers resolve their mapping by compiling, never by a
hand-authored table — see
openspec/changes/duckdb-contract-type-portability/adr-type-mapping-strategy.md.
Dialect -> profile target name resolution lives in project.py (ProjectConfig),
since it depends on the target project's own profiles.yml, not a constant.
"""

from __future__ import annotations

import json

# No shell=True anywhere in this module — list-args subprocess.run (used
# below) is the safe form bandit itself recommends over shell invocation.
import subprocess  # nosec B404
from abc import ABC, abstractmethod
from collections.abc import Iterable
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from dbt_portable.constants import CONFIDENCE_COMPILE, CONFIDENCE_RUN
from dbt_portable.project import ProjectConfig


def _adapter_version(dialect: str) -> str:
    for dist_name in (f"dbt-{dialect}", dialect):
        try:
            return version(dist_name)
        except PackageNotFoundError:
            continue
    return "unknown"


def compile_probe(
    config: ProjectConfig, filename_stem: str, content: str, dialect: str, error_label: str
) -> str:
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
    target_name = config.resolve_target_name(dialect)
    repo_root = config.project_dir
    probe_path = repo_root / "models" / f"{filename_stem}.sql"
    probe_path.write_text(content, encoding="utf-8")
    try:
        # No shell=True, args are a fixed list (not a shell string built from
        # untrusted input) — target_name comes from
        # ProjectConfig.resolve_target_name (validated against profiles.yml,
        # not raw CLI/user text) and filename_stem is always one of this
        # module's own hardcoded PROBE_MODEL_NAME constants. "dbt" is
        # deliberately resolved via PATH, not a hardcoded absolute path, so
        # this respects whichever venv/adapter set is currently active.
        result = subprocess.run(  # nosec B603 B607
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


def macro_implementations(config: ProjectConfig, dialect: str, macros: Iterable[str]) -> dict[str, str]:
    """Which implementation `adapter.dispatch()` picks for each dbt macro, read from
    the manifest of the compile that just ran: `<adapter>__<macro>`, or the
    `default__<macro>` fallback, which can compile and still not suit the adapter."""
    manifest = config.project_dir / "target" / "manifest.json"
    if not manifest.exists():
        return {}
    known = {m["name"] for m in json.loads(manifest.read_text(encoding="utf-8")).get("macros", {}).values()}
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
