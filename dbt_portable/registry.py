"""Public API to add detection rules and rewrite strategies without forking.

    # portability_rules.py, listed under `rules:` in dbt_portable.yml
    from dbt_portable import CONFIDENCE_RUN, register_strategy

    register_strategy("my-strategy", rewrite, confidence=CONFIDENCE_RUN)

A rule finds a pattern and may fix it (`register_rule`). A strategy supplies the SQL
for an expression the built-in detection already reports but can't rewrite
(`register_strategy`). Both must say how sure their findings are: there is no default.

Out of scope, on purpose: shipping dbt macros. No command writes `.sql` macro files
into a project's `macros/`. A copied macro is frozen text that this tool can no longer
probe or update. If one is ever needed, it belongs in a separate, versioned dbt
package installed with `packages.yml` and `dbt deps`.
"""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path

from sqlglot import exp

from dbt_portable.builtin_rules import BUILTIN_RULES
from dbt_portable.constants import CONFIDENCE_ORDER, SUPPORT_LEVELS, SUPPORT_REGISTERED
from dbt_portable.findings import Match
from dbt_portable.rules_base import FILE_KINDS, Rule, RuleContext, RuleSpec, Strategy

PER_FINDING = "decided per finding"
_IN_PROCESS = "registered in Python"


class RuleRegistrationError(ValueError):
    """A rule or strategy that can't be registered, or that broke its contract."""


_rules: dict[str, RuleSpec] = {}
_strategies: dict[str, Strategy] = {}
#: Where registrations come from while a rule file is running.
_origin = _IN_PROCESS


def register_rule(
    name: str,
    rule: Rule | Callable[[RuleContext], Rule | None],
    *,
    confidence: str | Callable[[Match], str] | None = None,
    support: str | None = None,
    files: str | Iterable[str] = "sql",
) -> None:
    """Add a rule, applied before the built-in ones.

    `rule`: a Rule (usually a RegexRule), or a function building one from the dialects
    of the run, returning None when it doesn't apply to them.
    `confidence`: a CONFIDENCE_* tier, or a function giving the tier of each match. It
    replaces whatever the rule itself puts on its matches.
    `support`: a SUPPORT_* level. Required with a function, else read from the rule.
    `files`: which files to scan, among "sql", "models_yml", "seeds_yml", "project_yml".
    """
    _check_name(name)
    _check_confidence(name, confidence)
    kinds = (files,) if isinstance(files, str) else tuple(files)
    if not kinds or not set(kinds) <= set(FILE_KINDS):
        raise RuleRegistrationError(f"Rule '{name}': `files` must be among {', '.join(FILE_KINDS)}, got {kinds}")
    if not isinstance(rule, Rule) and not callable(rule):
        raise RuleRegistrationError(f"Rule '{name}': expected a Rule or a function building one, got {rule!r}")
    if support is None and not isinstance(rule, Rule):
        raise RuleRegistrationError(f"Rule '{name}': `support` is required when the rule is built by a function")
    level = support if support is not None else rule.support  # type: ignore[union-attr]
    if level not in SUPPORT_LEVELS:
        raise RuleRegistrationError(f"Rule '{name}': unknown support level {level!r}, use a SUPPORT_* constant")

    def _build(context: RuleContext) -> list[Rule]:
        built = rule if isinstance(rule, Rule) else rule(RuleContext(context.source, context.targets, context.coexist))
        if built is None:
            return []
        if not isinstance(built, Rule):
            raise RuleRegistrationError(f"Rule '{name}': its function returned {built!r}, not a Rule")
        return [_ExternalRule(name, built, confidence, support)]  # type: ignore[arg-type]

    _rules[name] = RuleSpec(
        name=name,
        files=kinds,
        support=level,
        confidence=PER_FINDING if callable(confidence) else str(confidence),
        build=_build,
        origin=_origin,
    )


def register_strategy(
    name: str,
    rewrite: Callable[[exp.Expr, str], str | None],
    *,
    confidence: str | Callable[[exp.Expr, str], str] | None = None,
) -> None:
    """Add a last resort for SQL that no dbt macro and no trusted translation covers.

    `rewrite(node, target)` gets the sqlglot expression and the target dialect, and
    returns plain SQL for that dialect (no Jinja), or None if it doesn't cover it.
    The result is only written once it has compiled on every dialect.
    `confidence`: a CONFIDENCE_* tier, or a function of the same (node, target).
    """
    _check_name(name)
    _check_confidence(name, confidence)
    if not callable(rewrite):
        raise RuleRegistrationError(f"Strategy '{name}': `rewrite` must be a function, got {rewrite!r}")

    def _rewrite(node: exp.Expr, target: str) -> tuple[str, str] | None:
        sql = rewrite(node.copy(), target)
        if sql is None:
            return None
        return sql, _checked_tier(name, confidence(node.copy(), target) if callable(confidence) else confidence)

    _strategies[name] = Strategy(
        name=name,
        rewrite=_rewrite,
        support=SUPPORT_REGISTERED,
        confidence=PER_FINDING if callable(confidence) else str(confidence),
        origin=_origin,
    )


def registered_rules() -> list[RuleSpec]:
    return list(_rules.values())


def registered_strategies() -> list[Strategy]:
    return list(_strategies.values())


def clear() -> None:
    """Forget every registration."""
    _rules.clear()
    _strategies.clear()


def load_rule_files(paths: Iterable[Path]) -> None:
    """Run a project's rule files. Drops what earlier files registered, so that one
    project's rules never apply to another; keeps what was registered in Python."""
    global _origin
    for registered in (_rules, _strategies):
        for name in [n for n, entry in registered.items() if entry.origin != _IN_PROCESS]:
            del registered[name]
    for number, path in enumerate(paths):
        module_name = f"_dbt_portable_rules_{number}"
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise RuleRegistrationError(f"Rule file {path} is not a Python file")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        _origin = path.name
        try:
            spec.loader.exec_module(module)
        except Exception as exc:
            raise RuleRegistrationError(f"Rule file {path} failed: {exc}") from exc
        finally:
            _origin = _IN_PROCESS


class _ExternalRule(Rule):
    """Puts the registered confidence on every match, so that none is left to a default."""

    def __init__(self, name: str, rule: Rule, confidence: str | Callable[[Match], str], support: str | None) -> None:
        self._name = name
        self._rule = rule
        self._confidence = confidence
        self._support = support

    def find(self, text: str) -> list[Match]:
        return [
            replace(
                match,
                confidence=_checked_tier(
                    self._name, self._confidence(match) if callable(self._confidence) else self._confidence
                ),
                support=self._support or match.support,
            )
            for match in self._rule.find(text)
        ]

    def fix(self, text: str) -> str:
        return self._rule.fix(text)


def _check_name(name: str) -> None:
    if not name or not name.strip():
        raise RuleRegistrationError("A rule needs a name")
    if name in _rules or name in _strategies or any(name == spec.name for spec in BUILTIN_RULES):
        raise RuleRegistrationError(f"A rule named '{name}' is already registered")


def _check_confidence(name: str, confidence: object) -> None:
    if confidence is None:
        raise RuleRegistrationError(
            f"'{name}' does not say how sure its findings are. Pass `confidence`: one of "
            f"{', '.join(CONFIDENCE_ORDER)}, or a function returning one."
        )
    if not callable(confidence):
        _checked_tier(name, confidence)


def _checked_tier(name: str, tier: object) -> str:
    if tier not in CONFIDENCE_ORDER:
        raise RuleRegistrationError(f"'{name}': unknown confidence {tier!r}, expected one of {', '.join(CONFIDENCE_ORDER)}")
    return str(tier)
