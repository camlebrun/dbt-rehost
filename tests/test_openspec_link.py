from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
_spec = importlib.util.spec_from_file_location("link", ROOT / ".github" / "scripts" / "check_openspec_link.py")
link = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(link)


@pytest.mark.parametrize(
    ("body", "ok"),
    [
        ("OpenSpec change: `some-change` (split from x), section 7/8.\r\n\r\n## What", True),
        ("intro\nOpenSpec change: old-change", True),
        ("OpenSpec change: none (typo)", True),
        ("OpenSpec change: none", False),
        ("OpenSpec change: archive", False),
        ("OpenSpec change: unknown-change", False),
        ("OpenSpec change: <!-- `some-change` -->\n\n## What changes", False),
        ("no link", False),
        ("", False),
    ],
)
def test_pr_description_names_a_change(body, ok, tmp_path, monkeypatch):
    (tmp_path / "some-change").mkdir()
    (tmp_path / "archive" / "2026-07-14-old-change").mkdir(parents=True)
    monkeypatch.setattr(link, "CHANGES", tmp_path)
    assert (link.check(body) is None) is ok
