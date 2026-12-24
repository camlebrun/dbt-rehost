"""What each dialect needs written differently to return BigQuery's values: one module per
target, one function per sqlglot node. None means this shape isn't covered.

Nothing here is written into a project until `conformance/run.py` has executed it: see
`evidence.py`.
"""

from __future__ import annotations

from sqlglot import exp

from dbt_portable.dialects import clickhouse, duckdb, postgres, snowflake, trino
from dbt_portable.dialects.common import Rules

RULES: dict[str, Rules] = {
    "clickhouse": clickhouse.RULES,
    "duckdb": duckdb.RULES,
    "postgres": postgres.RULES,
    "snowflake": snowflake.RULES,
    "trino": trino.RULES,
}


def dialect_sql(node: exp.Expr, target: str, windowed: bool) -> str | None:
    rule = RULES.get(target, {}).get(type(node))
    if rule is None or (windowed and isinstance(node, exp.GroupConcat)):
        return None
    return rule(node)
