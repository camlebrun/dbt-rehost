from __future__ import annotations

import re

import pytest
import yaml
from sqlglot import exp

from dbt_portable import (
    CONFIDENCE_COMPILE,
    CONFIDENCE_RUN,
    CONFIDENCE_SQLGLOT,
    SUPPORT_MANUAL,
    SUPPORT_NATIVE,
    SUPPORT_NO_MACRO,
    Match,
    RegexRule,
    Rule,
    RuleRegistrationError,
    cli,
    register_rule,
    register_strategy,
    registry,
)
from dbt_portable.builtin_rules import BUILTIN_RULES, BuiltinContext
from dbt_portable.constants import SUPPORT_REGISTERED
from dbt_portable.evidence import bundled_evidence
from dbt_portable.project import ProjectConfig, ProjectConfigError, load_project_config
from dbt_portable.sql_rewriter import Macro, SqlRewriter

TYPES = dict.fromkeys(("string", "int64", "float64", "numeric", "bool", "date", "timestamp"), "x")
RULE_FILE = """
import re
from dbt_portable import CONFIDENCE_RUN, RegexRule, register_rule

register_rule(
    "legacy-schema",
    RegexRule(re.compile(r"legacy_schema"), kind="legacy schema", describe=lambda m: "core", replacement=lambda m: "core"),
    confidence=CONFIDENCE_RUN,
)
"""


@pytest.fixture(autouse=True)
def empty_registry():
    registry.clear()
    yield
    registry.clear()


@pytest.fixture
def project(make_project, tmp_path, monkeypatch):
    """BigQuery and DuckDB, with nothing really compiled."""
    monkeypatch.setattr("dbt_portable.scanner.TypeProber", lambda config: type("P", (), {"get": lambda self, d: TYPES})())
    monkeypatch.setattr("dbt_portable.scanner.probed_macros", lambda *args: lambda name: Macro(True, CONFIDENCE_COMPILE))
    monkeypatch.setattr("dbt_portable.scanner.compile_check", lambda config, rewrites: [True] * len(rewrites))
    monkeypatch.setattr("dbt_portable.scanner.render_calls", lambda config, calls, dialect: [f"<{c}>" for c in calls])
    monkeypatch.setenv("COLUMNS", "250")
    make_project(outputs={"dev": {"type": "bigquery"}, "local": {"type": "duckdb"}})
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "a.sql").write_text("select cast(x as string) from legacy_schema.t\n", encoding="utf-8")
    return tmp_path


def add_rule_file(project, content=RULE_FILE, name="portability_rules.py"):
    (project / name).write_text(content, encoding="utf-8")
    (project / "dbt_portable.yml").write_text(yaml.safe_dump({"rules": [name]}), encoding="utf-8")


def run(project, *args):
    return cli.main(["--project-dir", str(project), *args])


def regex_rule(**kwargs):
    return RegexRule(re.compile("legacy_schema"), kind="legacy schema", describe=lambda m: "core", **kwargs)


# -- registration contract -------------------------------------------------------


def test_confidence_is_mandatory():
    with pytest.raises(RuleRegistrationError, match="does not say how sure"):
        register_rule("r", regex_rule())
    with pytest.raises(RuleRegistrationError, match="does not say how sure"):
        register_strategy("s", lambda node, target: None)
    assert registry.registered_rules() == registry.registered_strategies() == []


@pytest.mark.parametrize(
    ("args", "kwargs", "message"),
    [
        (("r", regex_rule()), {"confidence": "probably"}, "unknown confidence"),
        (("r", regex_rule()), {"confidence": CONFIDENCE_RUN, "files": "yaml"}, "`files` must be"),
        (("r", regex_rule()), {"confidence": CONFIDENCE_RUN, "files": ()}, "`files` must be"),
        (("r", regex_rule()), {"confidence": CONFIDENCE_RUN, "support": "maybe"}, "unknown support"),
        (("r", lambda c: None), {"confidence": CONFIDENCE_RUN}, "`support` is required"),
        (("r", "not a rule"), {"confidence": CONFIDENCE_RUN}, "expected a Rule"),
        ((" ", regex_rule()), {"confidence": CONFIDENCE_RUN}, "needs a name"),
        (("sql-expressions", regex_rule()), {"confidence": CONFIDENCE_RUN}, "already registered"),
    ],
)
def test_invalid_rules_are_rejected(args, kwargs, message):
    with pytest.raises(RuleRegistrationError, match=message):
        register_rule(*args, **kwargs)
    assert registry.registered_rules() == []


def test_a_name_is_used_once():
    register_rule("r", regex_rule(), confidence=CONFIDENCE_RUN)
    with pytest.raises(RuleRegistrationError, match="already registered"):
        register_strategy("r", lambda node, target: None, confidence=CONFIDENCE_RUN)


# -- rules in a run --------------------------------------------------------------


def test_analyze_and_rewrites_include_a_registered_rule(project):
    add_rule_file(project)
    model = project / "models" / "a.sql"
    original = model.read_text(encoding="utf-8")

    assert run(project, "analyze") == 0
    report = (project / "docs" / "cross_database_portability.md").read_text(encoding="utf-8")
    assert "| legacy schema |" in report and "| run-verified | legacy-schema |" in report
    assert "cast(... as string)" in report

    for command in (["coexist"], ["migrate", "--target", "duckdb"]):
        model.write_text(original, encoding="utf-8")
        assert run(project, *command, "--yes") == 0
        assert "from core.t" in model.read_text(encoding="utf-8")
        assert "dbt.cast" in model.read_text(encoding="utf-8")


def test_registered_in_python_without_a_rule_file(project):
    register_rule("r", regex_rule(replacement=lambda m: "core"), confidence=CONFIDENCE_RUN)
    assert run(project, "coexist", "--yes") == 0
    assert "from core.t" in (project / "models" / "a.sql").read_text(encoding="utf-8")


def test_a_rule_can_depend_on_the_dialects(project):
    seen = []

    def _build(context):
        seen.append((context.source, context.targets, context.coexist))
        return regex_rule(replacement=lambda m: "core") if "snowflake" in context.targets else None

    register_rule("r", _build, confidence=CONFIDENCE_RUN, support=SUPPORT_NATIVE)
    assert run(project, "migrate", "--target", "duckdb", "--yes") == 0
    assert "legacy_schema" in (project / "models" / "a.sql").read_text(encoding="utf-8")
    assert seen == [("bigquery", ("duckdb",), False)]


def test_a_rule_can_target_yml_files(project):
    (project / "models" / "a.yml").write_text("schema: legacy_schema\n", encoding="utf-8")
    register_rule("r", regex_rule(replacement=lambda m: "core"), confidence=CONFIDENCE_RUN, files="models_yml")
    assert run(project, "coexist", "--yes") == 0
    assert (project / "models" / "a.yml").read_text(encoding="utf-8") == "schema: core\n"
    assert "legacy_schema" in (project / "models" / "a.sql").read_text(encoding="utf-8")


class _SilentAboutConfidence(Rule):
    def find(self, text):
        return [Match(line=1, snippet="x", macro="y", kind="k", support=SUPPORT_NATIVE)]


def _find(name="r"):
    ((rule,),) = [spec.build(_context()) for spec in registry.registered_rules()]
    return rule.find("select 1")


def test_registered_confidence_wins_over_the_default_of_a_match():
    register_rule("r", _SilentAboutConfidence(), confidence=CONFIDENCE_RUN, support=SUPPORT_NO_MACRO)
    (match,) = _find()
    assert (match.confidence, match.support) == (CONFIDENCE_RUN, SUPPORT_NO_MACRO)


def test_confidence_can_be_decided_per_finding():
    register_rule("r", _SilentAboutConfidence(), confidence=lambda m: CONFIDENCE_COMPILE if m.snippet == "x" else "?")
    assert _find()[0].confidence == CONFIDENCE_COMPILE
    registry.clear()
    register_rule("r", _SilentAboutConfidence(), confidence=lambda m: None)
    with pytest.raises(RuleRegistrationError, match="unknown confidence None"):
        _find()


def test_a_builder_must_return_a_rule():
    register_rule("r", lambda c: "oops", confidence=CONFIDENCE_RUN, support=SUPPORT_NATIVE)
    with pytest.raises(RuleRegistrationError, match="not a Rule"):
        _find()


# -- strategies ------------------------------------------------------------------


def _try_cast(node, target):
    """What dbt's safe_cast doesn't do on Postgres."""
    return f"my_try_cast({node.this.sql(target)})" if isinstance(node, exp.TryCast) else None


def _rewriter(compiles=True, coexist=True, targets=("postgres",), evidence=lambda target, key: None):
    return SqlRewriter(
        "bigquery",
        targets,
        lambda name: Macro(name != "safe_cast", CONFIDENCE_COMPILE),
        coexist,
        compile_check=lambda rewrites: [compiles] * len(rewrites),
        strategies=registry.registered_strategies(),
        evidence=evidence,  # nothing was executed: what a strategy is for
    )


SQL = "select safe_cast(a as int64) from t"


def test_a_strategy_fills_in_what_is_only_reported():
    assert _rewriter().find(SQL)[0].support == SUPPORT_NO_MACRO
    assert _rewriter().fix(SQL) == SQL

    register_strategy("try-cast", _try_cast, confidence=CONFIDENCE_RUN)
    (match,) = _rewriter().find(SQL)
    assert (match.support, match.confidence) == (SUPPORT_REGISTERED, CONFIDENCE_RUN)
    assert _rewriter(coexist=False).fix(SQL) == "select my_try_cast(a) from t"
    fixed = _rewriter().fix(SQL)
    assert "{% else %}my_try_cast(a){% endif %}" in fixed and "safe_cast(a as int64)" in fixed
    assert _rewriter().fix(fixed) == fixed


def test_a_strategy_is_not_written_until_it_compiles():
    register_strategy("try-cast", _try_cast, confidence=CONFIDENCE_RUN)
    rewriter = _rewriter(compiles=False)
    assert rewriter.fix(SQL) == SQL
    (match,) = rewriter.find(SQL)
    assert match.support == SUPPORT_NO_MACRO and "the registered translation does not compile" in match.macro


def test_a_strategy_never_replaces_a_built_in_step():
    register_strategy("greedy", lambda node, target: "wrong()", confidence=CONFIDENCE_RUN)
    proven = _rewriter(evidence=bundled_evidence)
    assert proven.fix("select cast(a as int64) from t") == "select {{ dbt.cast('a', dbt.type_bigint()) }} from t"
    assert "wrong" not in proven.fix("select if(a, b, c) from t")


def test_a_strategy_replaces_a_manual_macro():
    sql = "select date_trunc(d, month) from t"
    assert _rewriter().find(sql)[0].support == SUPPORT_MANUAL
    register_strategy("trunc", lambda node, target: "date_trunc('month', d)::date", confidence=CONFIDENCE_RUN)
    assert _rewriter(coexist=False).fix(sql) == "select date_trunc('month', d)::date from t"


def test_a_strategy_missing_one_target_changes_nothing():
    register_strategy("s", lambda n, t: _try_cast(n, t) if t == "postgres" else None, confidence=CONFIDENCE_RUN)
    assert _rewriter(targets=("postgres", "clickhouse")).fix(SQL) == SQL


def test_strategy_confidence_per_expression_and_parentheses():
    register_strategy("s", lambda node, target: "a + 1", confidence=lambda node, target: CONFIDENCE_SQLGLOT)
    assert _rewriter().find(SQL)[0].confidence == CONFIDENCE_SQLGLOT
    assert _rewriter(coexist=False).fix("select 2 * safe_cast(a as int64) from t") == "select 2 * (a + 1) from t"


# -- rule files ------------------------------------------------------------------


def test_rules_of_one_project_do_not_leak_into_the_next(project, capsys):
    register_rule("in-python", regex_rule(), confidence=CONFIDENCE_RUN)
    add_rule_file(project)
    assert run(project, "rules", "list") == run(project, "rules", "list") == 0
    assert "legacy-schema" in capsys.readouterr().out
    (project / "dbt_portable.yml").unlink()
    assert run(project, "rules", "list") == 0
    out = capsys.readouterr().out
    assert "legacy-schema" not in out and "in-python" in out


def test_a_broken_rule_file_is_named(project, capsys):
    add_rule_file(project, "from dbt_portable import register_rule\nregister_rule('r', None)\n")
    assert run(project, "analyze") == 1
    error = " ".join(capsys.readouterr().err.split())
    assert "portability_rules.py" in error and "does not say how sure" in error


@pytest.mark.parametrize(("rules", "message"), [("a.py", "must be a list"), ([1], "must be a list"), (["a.py"], "not exist")])
def test_invalid_rules_setting(project, rules, message):
    (project / "dbt_portable.yml").write_text(yaml.safe_dump({"rules": rules}), encoding="utf-8")
    with pytest.raises(ProjectConfigError, match=message):
        load_project_config(project)


# -- rules list ------------------------------------------------------------------


def test_rules_list_tells_built_in_from_registered(project, capsys):
    add_rule_file(project)
    register_strategy("try-cast", _try_cast, confidence=lambda node, target: CONFIDENCE_RUN)
    assert run(project, "rules", "list") == 0
    lines = capsys.readouterr().out.splitlines()

    def _row(name):
        return next(line for line in lines if f" {name} " in line)

    for spec in BUILTIN_RULES:
        assert "built-in" in _row(spec.name)
    assert "portability_rules.py" in _row("legacy-schema") and CONFIDENCE_RUN in _row("legacy-schema")
    assert "registered in Python" in _row("try-cast") and registry.PER_FINDING in _row("try-cast")


def _context(source="bigquery", targets=("duckdb",), project_dir=None):
    return BuiltinContext(
        source=source,
        targets=targets,
        coexist=True,
        config=ProjectConfig(project_dir=project_dir, profile_name="p", profile_outputs={}),
        prober=type("P", (), {"get": lambda self, d: dict.fromkeys(TYPES, d)})(),
        macro=lambda name: Macro(True, CONFIDENCE_COMPILE),
        compile_check=lambda rewrites: [True] * len(rewrites),
    )


@pytest.mark.parametrize("spec", BUILTIN_RULES, ids=lambda spec: spec.name)
def test_built_in_listing_matches_the_real_rules(spec, tmp_path):
    rules = spec.build(_context(targets=("trino",), project_dir=tmp_path) if "missing-strategy" in spec.name else _context())
    assert rules or spec.name == "contract-consistency"
    if spec.name in ("sql-expressions", "jinja-repairs", "contract-other-types"):  # listed as varying per finding
        return
    assert {(rule.support, rule.confidence) for rule in rules} <= {(spec.support, spec.confidence)}


def test_no_command_writes_macro_files(project):
    (project / "macros").mkdir()
    add_rule_file(project)
    for command in (["coexist", "--yes"], ["rules", "list"], ["init", "--force"]):
        run(project, *command)
    assert list((project / "macros").iterdir()) == []


STRANGER_YML = """version: 2
sources:
  - name: shop
    tables:
      - name: orders
        freshness:
          error_after: {count: 49, period: hour}
      - name: archive
        freshness:
          error_after: {count: 120, period: day}
seeds:
  - name: seed_scraping__stations_brands
"""


@pytest.mark.parametrize("command", [["migrate", "--target", "duckdb"], ["coexist"]])
def test_nothing_of_one_project_is_added_to_another(project, command):
    """A freshness threshold or a seed name says nothing about where someone else's data is."""
    (project / "models" / "sources.yml").write_text(STRANGER_YML, encoding="utf-8")

    run(project, *command, "--yes", "--no-types")

    assert (project / "models" / "sources.yml").read_text(encoding="utf-8") == STRANGER_YML
