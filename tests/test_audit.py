from __future__ import annotations

import json

import pytest

from dbt_portable import audit
from dbt_portable.constants import SUPPORT_CONFIG_WARNING, SUPPORT_NATIVE, SUPPORT_NO_MACRO, SUPPORT_SQLGLOT_FALLBACK
from dbt_portable.findings import Finding


def finding(tmp_path, support, line=1, **kwargs):
    defaults = {"kind": "K(...)", "snippet": "k(a)", "macro": "new(a)", "rule": "sql-expressions"}
    return Finding(file=tmp_path / "models" / "a.sql", line=line, support=support, **{**defaults, **kwargs})


def build(tmp_path, findings, command="analyze", **kwargs):
    files = [tmp_path / "models" / "a.sql", tmp_path / "models" / "clean.sql"]
    return audit.build(
        command=command, project_dir=tmp_path, source="bigquery", targets=["duckdb"], files=files, findings=findings, **kwargs
    )


def test_what_a_human_must_do_is_set_apart(tmp_path):
    found = [(SUPPORT_NO_MACRO, 9), (SUPPORT_NATIVE, 2), (SUPPORT_CONFIG_WARNING, 5)]
    report = build(tmp_path, [finding(tmp_path, support, line) for support, line in found])
    assert [(i["id"], i["line"], i["status"]) for i in report["findings"]] == [
        (1, 2, "automatic"),
        (2, 5, "manual"),
        (3, 9, "manual"),
    ]
    automatic, _, manual = report["findings"]
    assert (automatic["rewrite"], automatic["advice"], automatic["why_manual"]) == ("new(a)", None, None)
    assert (manual["rewrite"], manual["advice"]) == (None, "new(a)") and manual["why_manual"]
    assert manual["dialects"] == ["duckdb"]
    assert report["summary"]["by_status"] == {"automatic": 1, "if_it_compiles": 0, "manual": 2}
    assert report["files"] == [
        {
            "path": "models/a.sql",
            "model": "a",
            "findings": 3,
            "manual": 2,
            "lines": [2, 5, 9],
            "manual_lines": [5, 9],
            "changed": False,
        },
        {
            "path": "models/clean.sql",
            "model": "clean",
            "findings": 0,
            "manual": 0,
            "lines": [],
            "manual_lines": [],
            "changed": False,
        },
    ]
    assert report["summary"]["automatic_percent"] == 33.3


def test_only_a_rewrite_knows_what_compiles(tmp_path):
    findings = [finding(tmp_path, SUPPORT_SQLGLOT_FALLBACK)]
    assert build(tmp_path, findings)["findings"][0]["status"] == "if_it_compiles"
    assert build(tmp_path, findings, "migrate", changes=[])["findings"][0]["status"] == "automatic"


@pytest.mark.parametrize("name", ["report.md", "report.json", "report"])
def test_both_formats_are_written(tmp_path, name):
    report = build(tmp_path, [finding(tmp_path, SUPPORT_NATIVE)])
    markdown, data = audit.write(tmp_path / "out" / name, report)
    assert (markdown.name, data.name) == ("report.md", "report.json")
    assert json.loads(data.read_text(encoding="utf-8")) == report
    assert str(tmp_path) not in markdown.read_text(encoding="utf-8") + data.read_text(encoding="utf-8")


def test_markdown_shows_every_detail(tmp_path):
    changes = [(tmp_path / "models" / "a.sql", "select k(a)", "select new(a)")]
    findings = [finding(tmp_path, SUPPORT_NATIVE, kind="a|b", snippet="`k`"), finding(tmp_path, SUPPORT_NO_MACRO, 4, end_line=6)]
    text = audit.to_markdown(build(tmp_path, findings, "migrate", changes=changes, applied=False))
    assert "Dry run: no file was changed." in text and "| Files to change | 1 |" in text
    assert "## To do by hand (1)" in text and "`models/a.sql:4-6`, for duckdb" in text
    assert "a\\|b" in text and "+select new(a)" in text
    assert "| **a** | `models/a.sql` | 2 | 1 | 4 |" in text and "### a, lines 4-6: " in text
    assert "| **clean** | `models/clean.sql` | 0 | 0 |  |" in text
    applied = audit.to_markdown(build(tmp_path, [], "migrate", changes=changes, applied=True))
    assert "The files were rewritten." in applied and "Nothing." in applied


def test_a_code_block_survives_backticks(tmp_path):
    text = audit.to_markdown(build(tmp_path, [finding(tmp_path, SUPPORT_NO_MACRO, snippet="```x```")]))
    assert "````sql\n```x```\n````" in text
