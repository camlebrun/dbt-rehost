from __future__ import annotations

import re

from dbt_portable.rules_base import ConcatRule, RegexRule


def make_rule(**overrides):
    defaults = dict(
        pattern=re.compile(r"FOO\(\)"),
        kind="FOO()",
        describe=lambda m: "dbt.bar()",
    )
    defaults.update(overrides)
    return RegexRule(**defaults)


def test_find_returns_match():
    rule = make_rule()
    matches = rule.find("select FOO()")
    assert len(matches) == 1
    assert matches[0].kind == "FOO()"
    assert matches[0].macro == "dbt.bar()"


def test_find_skips_matches_inside_jinja_comment():
    rule = make_rule()
    text = "{# a FOO() call in prose #}\nselect 1"
    assert rule.find(text) == []


def test_fix_applies_default_replacement():
    rule = make_rule()
    assert rule.fix("select FOO()") == "select {{ dbt.bar() }}"


def test_fix_noop_when_not_fixable():
    rule = make_rule(fixable=False)
    text = "select FOO()"
    assert rule.fix(text) == text


def test_fix_skips_already_fixed_via_idempotent_marker():
    rule = make_rule(
        replacement=lambda m: "dbt.bar() -- fixed",
        idempotent_marker="-- fixed",
    )
    once = rule.fix("select FOO()")
    twice = rule.fix(once)
    assert once == twice


def test_already_fixed_override_takes_precedence():
    rule = make_rule(already_fixed=lambda text, m: True)
    assert rule.find("select FOO()") == []


def test_kind_can_be_callable():
    rule = make_rule(kind=lambda m: "dynamic-kind")
    assert rule.find("select FOO()")[0].kind == "dynamic-kind"


def test_concat_rule_find_and_fix():
    rule = ConcatRule()
    text = "select CONCAT(a, b) as c"
    matches = rule.find(text)
    assert len(matches) == 1
    assert matches[0].macro == 'dbt.concat(["a", "b"])'
    assert rule.fix(text) == 'select {{ dbt.concat(["a", "b"]) }} as c'


def test_concat_rule_skips_comment():
    rule = ConcatRule()
    text = "{# CONCAT(a, b) in prose #}\nselect 1"
    assert rule.find(text) == []
    assert rule.fix(text) == text
