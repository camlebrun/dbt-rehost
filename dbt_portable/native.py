"""SQL for what neither a dbt macro nor sqlglot gets right on its own.

`date_trunc` or `listagg` have a macro whose arguments or result type vary by adapter;
sqlglot's `TO_HEX` changes the case on Snowflake. Here each function is allowed one target
at a time, only where the two warehouses are documented to agree, or a difference is made
up for. Everything else stays with a human, with a proposal.

What is written by hand here is executed on DuckDB by tests/test_native_values.py. For a
target that was never executed it is only proposed in the report, not written.
"""

from __future__ import annotations

from typing import NamedTuple

from sqlglot import exp

from dbt_portable.sql_detector import NO_EQUIVALENT, generate

#: Where tests/test_native_values.py executes what is written by hand here.
EXECUTED_TARGETS = {"duckdb"}

_TIME_UNITS = {"MICROSECOND", "MILLISECOND", "SECOND", "MINUTE", "HOUR", "DAY"}
_MICROSECONDS = {
    "MILLISECOND": 1_000,
    "SECOND": 1_000_000,
    "MINUTE": 60_000_000,
    "HOUR": 3_600_000_000,
    "DAY": 86_400_000_000,
}
_DATE_UNITS = {"DAY", "MONTH", "QUARTER", "YEAR"}  # WEEK starts on another day elsewhere

#: Functions for which sqlglot's translation returns the same value on these targets.
_SAME_VALUE: dict[type[exp.Expr], frozenset[str]] = {
    exp.AnyValue: frozenset({"clickhouse", "duckdb", "postgres", "snowflake", "trino"}),
    exp.CurrentTimestamp: frozenset({"duckdb", "postgres", "snowflake", "trino"}),
    exp.LastDay: frozenset({"duckdb", "postgres", "snowflake", "trino"}),
    exp.LogicalOr: frozenset({"duckdb", "postgres", "snowflake", "trino"}),
    exp.MD5: frozenset({"duckdb", "postgres", "snowflake", "trino"}),
    # Not ClickHouse: it counts bytes.
    exp.StrPosition: frozenset({"duckdb", "postgres", "snowflake", "trino"}),
}


class Native(NamedTuple):
    sql: str
    writable: bool  # False: written by hand and never executed, so only proposed


def native(node: exp.Expr, trusted: str | None, source: str, target: str, windowed: bool) -> Native | None:
    """`node` for `target`, or None when there is nothing better than the usual steps.
    `trusted` is sqlglot's translation, if it holds together; `windowed` says an OVER
    clause follows."""
    if source != "bigquery":
        return None  # every line below was established from BigQuery's documentation
    sql = _native_sql(node, trusted, target, windowed)
    return None if sql is None else Native(sql, target in EXECUTED_TARGETS or sql == trusted)


def _native_sql(node: exp.Expr, trusted: str | None, target: str, windowed: bool) -> str | None:
    unit = _unit(node)
    if isinstance(node, exp.GroupConcat):
        return _listagg(node, target, windowed)
    if isinstance(node, exp.DateTrunc):
        return _date_trunc(node, trusted, target, unit)
    if isinstance(node, exp.TimestampTrunc):
        known = unit in _TIME_UNITS | _DATE_UNITS and not node.args.get("zone")
        return trusted if known and target in ("duckdb", "snowflake", "trino") else None
    if isinstance(node, exp.TimestampDiff):
        return _timestamp_diff(node, trusted, target, unit)
    if isinstance(node, (exp.DateAdd, exp.DateSub)):
        return _date_add(node, target, unit)
    if isinstance(node, (exp.TimestampAdd, exp.TimestampSub, exp.DatetimeAdd, exp.DatetimeSub)):
        return _add(node, trusted, target, unit)
    if isinstance(node, exp.LastDay) and unit not in (None, "MONTH"):
        return None
    if isinstance(node, exp.StrPosition) and (node.args.get("position") or node.args.get("occurrence")):
        return None
    if node.find(exp.HavingMax):
        return None
    if target in _SAME_VALUE.get(type(node), ()):
        return trusted
    return {"duckdb": _duckdb, "snowflake": _snowflake}.get(target, lambda n: None)(node)


def _duckdb(node: exp.Expr) -> str | None:
    if isinstance(node, exp.JSONExtractScalar) and node.args.get("scalar_only"):
        # JSON_VALUE first: like BigQuery, NULL when the path leads to an object.
        return f"({generate(node, 'duckdb')})"
    if isinstance(node, exp.RegexpExtract) and not node.args.get("position") and not node.args.get("occurrence"):
        # Not REGEXP_EXTRACT, which returns '' instead of NULL without a match.
        return generate(node, "duckdb")
    return None


def _snowflake(node: exp.Expr) -> str | None:
    value = node.this.sql("snowflake") if isinstance(node.this, exp.Expr) else ""
    if isinstance(node, exp.LowerHex):
        return f"LOWER(HEX_ENCODE({value}))"  # TO_CHAR gives upper case
    if isinstance(node, exp.RegexpLike) and not node.args.get("flag"):
        # Not REGEXP_LIKE, which must match the whole string there.
        return f"(REGEXP_INSTR({value}, {node.expression.sql('snowflake')}) > 0)"
    if isinstance(node, exp.Date) and value and not node.args.get("zone") and not node.expressions:
        return f"TO_DATE({value})"
    if isinstance(node, exp.StrToDate) and isinstance(node.args.get("format"), exp.Literal):
        call = generate(node, "snowflake") or ""
        return f"TO_{call}" if call.startswith("DATE(") else None
    if isinstance(node, exp.UnixSeconds):
        return f"DATE_PART(EPOCH_SECOND, {value})"
    if isinstance(node, exp.UnixToTime) and not node.args.get("scale"):
        return f"TO_TIMESTAMP_NTZ({value})"
    return None


def _date_trunc(node: exp.Expr, trusted: str | None, target: str, unit: str | None) -> str | None:
    start = node.args["unit"].name.upper() if isinstance(node.args.get("unit"), exp.WeekStart) else None
    start = "MONDAY" if unit == "ISOWEEK" else start
    if start in ("MONDAY", "SUNDAY"):
        date = node.this.sql(target)
        if target == "duckdb":
            # DATE_TRUNC('WEEK') starts on Monday there, ISODOW is 1 on Monday and 7 on Sunday.
            days = f"ISODOW({date}) - 1" if start == "MONDAY" else f"ISODOW({date}) % 7"
            return f"CAST({date} - INTERVAL ({days}) DAY AS DATE)"
        if target == "snowflake":
            # DATE_TRUNC('WEEK') depends on the account's WEEK_START there.
            days = f"1 - DAYOFWEEKISO({date})" if start == "MONDAY" else f"-MOD(DAYOFWEEKISO({date}), 7)"
            return f"DATEADD(DAY, {days}, {date})"
        return None
    if unit not in _DATE_UNITS or trusted is None:
        return None
    if target == "duckdb":
        return f"CAST({trusted} AS DATE)"  # it returns a TIMESTAMP, even from a DATE
    return trusted if target in ("snowflake", "trino") else None


def _timestamp_diff(node: exp.Expr, trusted: str | None, target: str, unit: str | None) -> str | None:
    """BigQuery counts whole units, where most DATEDIFF count the boundaries crossed:
    from 10:59 to 11:01 there are 0 hours, not 1."""
    if unit not in _TIME_UNITS:
        return None
    end, start = node.this.sql(target), node.expression.sql(target)
    if target == "duckdb":
        return f"DATE_SUB('{unit}', {start}, {end})"
    if target == "snowflake":
        microseconds = f"TIMESTAMPDIFF(MICROSECOND, {start}, {end})"
        return f"TRUNC({microseconds} / {_MICROSECONDS[unit]})" if unit != "MICROSECOND" else microseconds
    return trusted if target == "trino" and unit != "MICROSECOND" else None


def _date_add(node: exp.Expr, target: str, unit: str | None) -> str | None:
    """A computed number of days or months; dbt's macro does the literal ones."""
    if unit not in {"DAY", "WEEK", "MONTH", "YEAR"} or not isinstance(node.expression, (exp.Column, exp.Paren)):
        return None
    date, amount = node.this.sql(target), f"({node.expression.sql(target)})"
    sign = "-" if isinstance(node, exp.DateSub) else ""
    if target == "duckdb":
        return f"CAST({date} + INTERVAL ({sign}{amount}) {unit} AS DATE)"
    return f"DATEADD({unit}, {sign}{amount}, {date})" if target == "snowflake" else None


def _unit(node: exp.Expr) -> str | None:
    unit = node.args.get("unit")
    return unit.name.upper() if isinstance(unit, (exp.Var, exp.Literal)) else None


def _add(node: exp.Expr, trusted: str | None, target: str, unit: str | None) -> str | None:
    datetime = isinstance(node, (exp.DatetimeAdd, exp.DatetimeSub))
    if unit not in (_TIME_UNITS | _DATE_UNITS if datetime else _TIME_UNITS):
        return None
    if target == "snowflake":
        amount = node.expression
        if not isinstance(amount, exp.Literal) or not amount.this.isdigit():
            return None
        sign = "-" if isinstance(node, (exp.TimestampSub, exp.DatetimeSub)) else ""
        return f"DATEADD({unit}, {sign}{amount.this}, {node.this.sql(target)})"
    return trusted if target in ("duckdb", "postgres") or (target == "trino" and not datetime) else None


def _listagg(node: exp.GroupConcat, target: str, windowed: bool) -> str | None:
    if node.find(exp.Limit):
        return None
    if node.args.get("separator") is None:
        node = node.copy()
        node.set("separator", exp.Literal.string(","))  # BigQuery's default, not everyone's
    translated = generate(node, target)
    if target in ("duckdb", "postgres"):
        return translated
    if target == "trino":
        return translated if node.find(exp.Order) else None  # Trino requires an order
    if target == "snowflake" and translated and not windowed:
        measure = node.this.this if isinstance(node.this, exp.Order) else node.this
        measure = measure.expressions[0] if isinstance(measure, exp.Distinct) else measure
        # On a group with only NULLs, Snowflake returns '' where BigQuery returns NULL.
        return f"IFF(COUNT({measure.sql(target)}) > 0, {translated}, NULL)"
    return None


def proposal(node: exp.Expr | None, target: str) -> str:
    """Native SQL to start from, for what is left to a human. Never written to a file."""
    if node is None:
        return "sqlglot could not parse this expression, check it by hand"
    if target == "snowflake":
        quantile = _quantile(node)
        if quantile:
            return f"PERCENTILE_CONT({quantile[1]}) WITHIN GROUP (ORDER BY {quantile[0].sql(target)})"
    if node.find(exp.Anonymous, exp.Dot):
        return f"function unknown to sqlglot, check that {target} has it"
    translated = generate(node, target)
    if translated is None or translated.upper() == node.sql("bigquery").upper():
        return NO_EQUIVALENT
    return translated


def _quantile(node: exp.Expr) -> tuple[exp.Expr, float] | None:
    """`APPROX_QUANTILES(x, n)[OFFSET(k)]` -> (x, k/n)"""
    if not isinstance(node, exp.Bracket) or not isinstance(node.this, exp.ApproxQuantiles) or node.args.get("offset") != 0:
        return None
    n, k = node.this.expression, node.expressions[0]
    if not (isinstance(n, exp.Literal) and isinstance(k, exp.Literal)):
        return None
    return node.this.this, int(k.this) / int(n.this)
