"""SQL a human can start from, for what no executed rewrite covers. Never written to a file."""

from __future__ import annotations

from sqlglot import exp

from dbt_portable.sql_detector import NO_EQUIVALENT, generate


def proposal(node: exp.Expr | None, target: str) -> str:
    if node is None:
        return "sqlglot could not parse this expression, check it by hand"
    if node.find(exp.Anonymous, exp.Dot):
        return f"function unknown to sqlglot, check that {target} has it"
    translated = generate(node, target)
    if translated is None or translated.upper() == node.sql("bigquery").upper():
        return NO_EQUIVALENT
    return translated
