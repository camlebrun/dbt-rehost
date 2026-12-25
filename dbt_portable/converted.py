"""Does dbt read the converted project on the target? `migrate` asks, so that the first thing to fix before
`dbt build` is in its report. Nothing is written in the user's project, and no connection is opened."""

from __future__ import annotations

import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

import yaml

from dbt_portable.probe_base import run_dbt
from dbt_portable.project import ProjectConfig

READ = "read"
REFUSED = "refused"
NOT_CHECKED = "not_checked"

#: What dbt writes in a project.
_OUTPUT_FOLDERS = {"target", "logs"}
_USUAL_FOLDERS = ("analyses", "macros", "models", "seeds", "snapshots", "tests")


@dataclass(frozen=True)
class OnTarget:
    #: `read`, `refused`, or `not_checked` when there is no dbt to ask.
    status: str
    #: dbt's own words. It stops at its first error.
    message: str = ""


def _resource_folders(project_dir: Path) -> set[Path]:
    """Where dbt looks for files: `model-paths` and the others, or their usual names."""
    settings = yaml.safe_load((project_dir / "dbt_project.yml").read_text(encoding="utf-8")) or {}
    declared = [path for key, paths in settings.items() if key.endswith("-paths") for path in paths or []]
    return {project_dir / path for path in (*_USUAL_FOLDERS, *declared)}


def _mirror(source: Path, folder: Path, changed: dict[Path, str], resources: set[Path]) -> None:
    """The folders of the models, macros... are real and their files are links: dbt doesn't follow a link to a folder."""
    folder.mkdir()
    for path in source.iterdir():
        if path in changed:
            (folder / path.name).write_text(changed[path], encoding="utf-8")
        elif path.is_dir() and any(path == r or path in r.parents or r in path.parents for r in resources):
            _mirror(path, folder / path.name, changed, resources)
        elif path.name not in _OUTPUT_FOLDERS:
            _link(path, folder / path.name)


def mirror_project(project_dir: Path, folder: Path, changed: dict[Path, str] | None = None) -> None:
    """A copy of the project in `folder`, where dbt can write. `changed`: the files with another text."""
    _mirror(project_dir, folder, changed or {}, _resource_folders(project_dir))


def _link(path: Path, link: Path) -> None:
    try:
        link.symlink_to(path, target_is_directory=path.is_dir())
    except OSError:  # Windows, without the right to
        if path.is_dir():
            shutil.copytree(path, link)
        else:
            shutil.copy2(path, link)


def _message(output: str) -> str:
    lines = [re.sub(r"^\d\d:\d\d:\d\d +", "", line).rstrip() for line in output.splitlines()]
    start = next((i + 1 for i, line in enumerate(lines) if "Encountered an error" in line), 0)
    return "\n".join(lines[start:]).strip()


def parse_on_target(config: ProjectConfig, dialect: str, changes: list[tuple[Path, str, str]]) -> OnTarget:
    """`changes`: (path, original, updated), written or not."""
    if shutil.which("dbt") is None:
        return OnTarget(NOT_CHECKED)
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name) / "project"
        mirror_project(config.project_dir, folder, {path: updated for path, _, updated in changes})
        done = run_dbt(config, folder, dialect, ["parse"])
    if done.returncode == 0:
        return OnTarget(READ)
    # The folder is gone: the message must name the files of the user.
    message = _message(done.stdout) or done.stderr.strip()
    for shown in {str(folder), str(Path(name).resolve() / "project")}:
        message = message.replace(shown, str(config.project_dir))
    return OnTarget(REFUSED, message)
