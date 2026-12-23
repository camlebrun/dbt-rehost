"""dbt-portable leaves date_trunc to a human, because its result type varies. Here it is
only called on DATE columns, where both dialects return the first day of the period."""

from sqlglot import exp

from dbt_portable import CONFIDENCE_RUN, register_strategy


def date_trunc(node, target):
    if target != "duckdb" or not isinstance(node, exp.DateTrunc):
        return None
    return f"cast(date_trunc('{node.unit.name.lower()}', {node.this.sql(target)}) as date)"


register_strategy("shop-date-trunc", date_trunc, confidence=CONFIDENCE_RUN)
