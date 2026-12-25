"""What each dialect needs written differently to return BigQuery's values: one module per
target, one function per sqlglot node. None means this shape isn't covered.

Nothing here is written into a project until `conformance/run.py` has executed it: see
`evidence.py`.
"""

from __future__ import annotations

from sqlglot import exp

from dbt_portable.dialects import clickhouse, duckdb, postgres, snowflake, trino
from dbt_portable.dialects.common import Rules, days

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


def _from_days(array: exp.Expr, alias: str, target: str) -> str | None:
    """`from unnest(generate_date_array(a, b)) as day`"""
    found = days(array)
    if found is None or (target in ("clickhouse", "snowflake") and array.find(exp.Column)):
        return None
    if target == "snowflake":
        start, end = (f"TO_DATE({value.sql(target)})" for value in (found.start, found.end))
        count = f"GREATEST(FLOOR(DATEDIFF(DAY, {start}, {end}) / {found.step}) + 1, 0)::INT"
        items = f"TABLE(FLATTEN(INPUT => ARRAY_GENERATE_RANGE(0, {count})))"
        return f"(SELECT DATEADD(DAY, value::INT * {found.step}, {start})::DATE AS {alias} FROM {items}) AS _{alias}"  # nosec B608
    written = RULES[target][exp.GenerateDateArray](array)
    if target == "clickhouse":
        return f"(SELECT arrayJoin({written}) AS {alias}) AS _{alias}"  # nosec B608
    return f"UNNEST({written}) AS _{alias}({alias})"


def from_unnest(node: exp.Expr, alias: str, target: str) -> str | None:
    """`from unnest([1, 2]) as a`, where the target doesn't take the alias of the array for a column."""
    if not isinstance(node, exp.Unnest) or len(node.expressions) != 1:
        return None
    array = node.expressions[0]
    if isinstance(array, exp.GenerateDateArray):
        return _from_days(array, alias, target)
    if target in ("duckdb", "trino"):  # DuckDB before 2 gives a row, `{'unnest': 1}`, for the alias alone
        return f"UNNEST({array.sql(target)}) AS _{alias}({alias})"
    # In a subquery, which can't read the columns of the other tables.
    if not isinstance(array, exp.Array) or not array.expressions or array.find(exp.Column):
        return None
    if target == "clickhouse":
        return f"(SELECT arrayJoin({array.sql(target)}) AS {alias}) AS _{alias}"
    if target == "snowflake" and all(isinstance(value, exp.Literal) for value in array.expressions):
        # Its items are VARIANT: the type has to be written.
        texts = {value.is_string for value in array.expressions}
        kind = "VARCHAR" if texts == {True} else "BIGINT" if all(value.is_int for value in array.expressions) else None
        items = f"TABLE(FLATTEN(INPUT => {array.sql(target)}))"
        return f"(SELECT value::{kind} AS {alias} FROM {items}) AS _{alias}" if kind else None  # nosec B608
    return None
