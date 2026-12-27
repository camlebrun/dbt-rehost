from __future__ import annotations

import pytest

from dbt_portable.findings import Match
from dbt_portable.rules_base import Rule
from dbt_portable.scanner import FileGroup, Scanner, build_file_groups, probed_macros
from dbt_portable.sql_rewriter import Macro

TYPES = dict.fromkeys(("string", "int64", "float64", "numeric", "bool", "date", "timestamp"), "x")
DIALECTS = ["bigquery", "clickhouse", "duckdb", "postgres", "snowflake", "trino"]


class _StubProber:
    def get(self, dialect, force=False):
        return TYPES


def file_groups(tmp_path, targets=("duckdb",), source="bigquery", coexist=True):
    works = Macro(True, "compile-verified")
    return build_file_groups(
        project_config(tmp_path), list(targets), coexist, source, prober=_StubProber(), macro=lambda name: works
    )


class _NoopRule(Rule):
    def find(self, text):
        return [Match(line=1, snippet="x", macro="y", kind="k", support="native")] if "FLAG" in text else []

    def fix(self, text):
        return text.replace("FLAG", "FIXED")


def test_build_file_groups_returns_one_group_per_file_category(tmp_path):
    groups = file_groups(tmp_path)
    assert len(groups) == 4
    assert groups[0].roots == ["models", "macros", "tests", "snapshots"]
    assert groups[1].roots == ["models"]
    assert groups[2].roots == ["seeds"]
    assert groups[3].roots == ["dbt_project.yml"]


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


@pytest.mark.parametrize("source", DIALECTS)
@pytest.mark.parametrize("target", DIALECTS)
@pytest.mark.parametrize("coexist", [True, False])
def test_rules_exist_for_every_pair(tmp_path, source, target, coexist):
    if source == target:
        with pytest.raises(ValueError, match="No target dialect"):
            file_groups(tmp_path, [target], source)
        return
    assert file_groups(tmp_path, [target], source, coexist)[0].rules


def test_analyze_after_rewrite_reports_nothing_that_was_fixed(tmp_path, monkeypatch):
    monkeypatch.setattr("dbt_portable.scanner.compile_check", lambda config, rewrites: [True] * len(rewrites))
    (tmp_path / "models").mkdir()
    model = tmp_path / "models" / "a.sql"
    model.write_text(
        "select safe_cast(a as int64), initcap(b), regexp_contains(c, r'^x'), concat(d, e), `type`,\n"
        "  approx_quantiles(p, 100)[offset(50)], date_sub(current_date(), interval 1 day)\nfrom t\n",
        encoding="utf-8",
    )
    scanner = Scanner(file_groups(tmp_path), tmp_path)
    assert len(scanner.collect_findings()[1]) == 8
    ((_, _, fixed),) = scanner.fix_all()
    model.write_text(fixed, encoding="utf-8")
    assert scanner.collect_findings()[1] == []
    assert scanner.fix_all() == []


def test_strategy_in_dbt_project_yml_is_scanned(tmp_path):
    (tmp_path / "dbt_project.yml").write_text("models:\n  +incremental_strategy: merge\n", encoding="utf-8")
    _, findings = Scanner(file_groups(tmp_path, ["clickhouse"]), tmp_path).collect_findings()
    assert [f.kind for f in findings] == ["incremental_strategy: merge"]


def test_probed_macros_need_every_dialect(tmp_path, monkeypatch):
    rendered = {"duckdb": "try_cast('1' as bigint)", "postgres": "cast('1' as bigint)"}

    class _Functions:
        def __init__(self, config):
            pass

        def get(self, dialect):
            return {"safe_cast": {"dbt_macro": rendered[dialect]}}

        def confidence(self, dialect):
            return {"safe_cast": "run-verified" if dialect == "duckdb" else "compile-verified"}

    monkeypatch.setattr("dbt_portable.scanner.FunctionProber", _Functions)
    assert probed_macros(project_config(tmp_path), ["duckdb"])("safe_cast") == Macro(True, "run-verified")
    assert probed_macros(project_config(tmp_path), ["duckdb", "postgres"])("safe_cast") == Macro(
        False, "compile-verified", frozenset({"postgres"})
    )
