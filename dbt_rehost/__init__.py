"""Audit and rewrite dbt SQL/YAML that isn't portable across warehouse dialects.

Command line: `dbt-rehost`, or `python -m dbt_rehost` (see cli.py).
Everything exported here except `main` is for registering your own rules (registry.py).
"""

from dbt_rehost.cli import main
from dbt_rehost.constants import (
    CONFIDENCE_COMPILE,
    CONFIDENCE_RUN,
    CONFIDENCE_SQLGLOT,
    SUPPORT_CONFIG_WARNING,
    SUPPORT_HARDCODED,
    SUPPORT_MANUAL,
    SUPPORT_NATIVE,
    SUPPORT_NO_MACRO,
    SUPPORT_TARGET_TERNARY,
)
from dbt_rehost.findings import Match
from dbt_rehost.registry import RuleRegistrationError, register_rule, register_strategy
from dbt_rehost.rules_base import RegexRule, Rule, RuleContext

__all__ = [
    "CONFIDENCE_COMPILE",
    "CONFIDENCE_RUN",
    "CONFIDENCE_SQLGLOT",
    "SUPPORT_CONFIG_WARNING",
    "SUPPORT_HARDCODED",
    "SUPPORT_MANUAL",
    "SUPPORT_NATIVE",
    "SUPPORT_NO_MACRO",
    "SUPPORT_TARGET_TERNARY",
    "Match",
    "RegexRule",
    "Rule",
    "RuleContext",
    "RuleRegistrationError",
    "main",
    "register_rule",
    "register_strategy",
]
