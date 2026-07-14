from __future__ import annotations

from dbt_portable.findings import Finding
from dbt_portable.report import Reporter


def test_write_report_creates_markdown(tmp_path):
    reporter = Reporter(tmp_path)
    finding = Finding(file=tmp_path / "models" / "a.sql", line=3, kind="k", snippet="s", macro="m")
    out = tmp_path / "docs" / "report.md"
    reporter.write_report(out, [tmp_path / "models" / "a.sql"], [finding])
    text = out.read_text(encoding="utf-8")
    assert "models/a.sql" in text
    assert "Files scanned: 1" in text
    assert "Total findings: 1" in text


def test_render_findings_table_no_crash(tmp_path):
    reporter = Reporter(tmp_path)
    finding = Finding(file=tmp_path / "models" / "a.sql", line=1, kind="k", snippet="s", macro="m")
    reporter.render_findings_table([finding])


def test_render_diff_no_crash(tmp_path):
    reporter = Reporter(tmp_path)
    path = tmp_path / "models" / "a.sql"
    reporter.render_diff(path, "select 1", "select 2")


def test_analyze_summary_report_path_relative_to_project(tmp_path):
    reporter = Reporter(tmp_path)
    out = tmp_path / "docs" / "report.md"
    reporter.analyze_summary(out, [], [])


def test_analyze_summary_report_path_outside_project(tmp_path):
    reporter = Reporter(tmp_path)
    out = tmp_path.parent / "outside" / "report.md"
    reporter.analyze_summary(out, [], [])


def test_fix_summary_nothing_to_fix(tmp_path):
    Reporter(tmp_path).fix_summary(0, apply=False)


def test_fix_summary_manual_only(tmp_path):
    Reporter(tmp_path).fix_summary(0, apply=False, manual_findings=2)


def test_fix_summary_applied(tmp_path):
    Reporter(tmp_path).fix_summary(3, apply=True)


def test_fix_summary_dry_run(tmp_path):
    Reporter(tmp_path).fix_summary(3, apply=False)
