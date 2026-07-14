from __future__ import annotations

from dbt_portable.findings import Match
from dbt_portable.rules_base import Rule
from dbt_portable.scanner import FileGroup, Scanner, build_file_groups


class _StubProber:
    def get_pair(self, source_dialect, target_dialect, force=False):
        types = {"string": "text", "int64": "bigint", "date": "date", "timestamp": "timestamp"}
        return types, types


class _NoopRule(Rule):
    def find(self, text):
        return [Match(line=1, snippet="x", macro="y", kind="k", support="native")] if "FLAG" in text else []

    def fix(self, text):
        return text.replace("FLAG", "FIXED")


def test_build_file_groups_returns_three_groups(tmp_path):
    groups = build_file_groups(project_config(tmp_path), "duckdb", hybrid=True, prober=_StubProber())
    assert len(groups) == 3
    assert groups[0].roots == ["models", "macros"]
    assert groups[1].roots == ["models"]
    assert groups[2].roots == ["seeds"]


def project_config(tmp_path):
    from dbt_portable.project import ProjectConfig

    return ProjectConfig(project_dir=tmp_path, profile_name="p", profile_outputs={})


def test_scanner_collect_findings_scans_all_roots(tmp_path):
    (tmp_path / "models").mkdir()
    (tmp_path / "macros").mkdir()
    (tmp_path / "models" / "a.sql").write_text("select FLAG", encoding="utf-8")
    (tmp_path / "macros" / "b.sql").write_text("select 1", encoding="utf-8")

    group = FileGroup(roots=["models", "macros"], suffixes=(".sql",), rules=[_NoopRule()])
    scanner = Scanner([group], tmp_path)
    files, findings = scanner.collect_findings()
    assert len(files) == 2
    assert len(findings) == 1
    assert findings[0].file == tmp_path / "models" / "a.sql"


def test_scanner_fix_all_writes_only_changed(tmp_path):
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "a.sql").write_text("select FLAG", encoding="utf-8")
    (tmp_path / "models" / "b.sql").write_text("select 1", encoding="utf-8")

    group = FileGroup(roots=["models"], suffixes=(".sql",), rules=[_NoopRule()])
    scanner = Scanner([group], tmp_path)
    changed = scanner.fix_all()
    assert len(changed) == 1
    path, original, updated = changed[0]
    assert path.name == "a.sql"
    assert updated == "select FIXED"


def test_scanner_iter_files_with_explicit_paths_respects_group_roots(tmp_path):
    (tmp_path / "models").mkdir()
    (tmp_path / "seeds").mkdir()
    (tmp_path / "models" / "a.sql").write_text("select FLAG", encoding="utf-8")
    (tmp_path / "seeds" / "a.yml").write_text("data_type: string", encoding="utf-8")

    seed_group = FileGroup(roots=["seeds"], suffixes=(".yml",), rules=[])
    scanner = Scanner([seed_group], tmp_path)
    # passing models/ explicitly should NOT make the seeds-only group scan it
    files, _ = scanner.collect_findings(paths=[tmp_path / "models", tmp_path / "seeds"])
    assert files == [tmp_path / "seeds" / "a.yml"]


def test_scanner_iter_files_with_explicit_single_file(tmp_path):
    (tmp_path / "models").mkdir()
    target = tmp_path / "models" / "a.sql"
    target.write_text("select FLAG", encoding="utf-8")

    group = FileGroup(roots=["models"], suffixes=(".sql",), rules=[_NoopRule()])
    scanner = Scanner([group], tmp_path)
    files, findings = scanner.collect_findings(paths=[target])
    assert files == [target]
    assert len(findings) == 1
