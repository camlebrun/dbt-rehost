"""`verify`: has any dialect's compiled SQL changed since it was last checked?"""

from __future__ import annotations

import difflib
import shutil
import subprocess  # nosec B404
import tempfile
from dataclasses import dataclass
from pathlib import Path

from dbt_portable.project import ProjectConfig

#: Meant to be committed: it is what CI compares against.
VERIFIED_DIR = Path(".dbt_portable") / "verified"


@dataclass(frozen=True)
class Drift:
    dialect: str
    path: str
    diff: str


def compile_project(config: ProjectConfig, dialect: str) -> dict[str, str]:
    """Compiled SQL of every node, by path. Unlike probing, this needs whatever the
    project's own models need: one that queries the warehouse at compile time
    (`run_query`) needs a live connection."""
    target = config.resolve_target_name(dialect)
    with tempfile.TemporaryDirectory() as target_path:
        result = subprocess.run(  # nosec B603 B607 — fixed args, no shell
            ["dbt", "compile", "--target", target, "--no-populate-cache", "--target-path", target_path],
            cwd=config.project_dir,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(f"`dbt compile --target {target}` failed:\n{result.stdout}\n{result.stderr}")
        compiled = Path(target_path) / "compiled"
        return {str(p.relative_to(compiled)): p.read_text(encoding="utf-8") for p in sorted(compiled.rglob("*.sql"))}


def save(config: ProjectConfig, dialect: str, compiled: dict[str, str]) -> None:
    root = config.project_dir / VERIFIED_DIR / dialect
    if root.exists():
        shutil.rmtree(root)
    for path, sql in compiled.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(sql, encoding="utf-8")


def drifts(config: ProjectConfig, dialect: str, compiled: dict[str, str]) -> list[Drift] | None:
    """Differences with the last verified state, or None if there isn't one."""
    root = config.project_dir / VERIFIED_DIR / dialect
    if not root.exists():
        return None
    verified = {str(p.relative_to(root)): p.read_text(encoding="utf-8") for p in root.rglob("*.sql")}
    return [
        Drift(
            dialect,
            path,
            "\n".join(
                difflib.unified_diff(
                    verified.get(path, "").splitlines(), compiled.get(path, "").splitlines(), "verified", "now", lineterm=""
                )
            ),
        )
        for path in sorted(verified.keys() | compiled.keys())
        if verified.get(path) != compiled.get(path)
    ]
