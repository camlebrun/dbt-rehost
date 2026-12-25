"""DuckDB. Its dates become a TIMESTAMP once truncated or shifted by an INTERVAL."""

from __future__ import annotations

from sqlglot import exp

from dbt_portable.dialects import common as c

D = "duckdb"


def _date_trunc(n: exp.Expr) -> str | None:
    unit, date = c.unit(n), n.this.sql(D)
    if unit == "MONDAY":
        return f"CAST(DATE_TRUNC('WEEK', {date}) AS DATE)"
    if unit == "SUNDAY":
        return f"CAST(DATE_TRUNC('WEEK', {date} + INTERVAL 1 DAY) - INTERVAL 1 DAY AS DATE)"
    return f"CAST(DATE_TRUNC('{unit}', {date}) AS DATE)" if unit in c.DATE_UNITS - {"WEEK"} else None


def _date_add(n: exp.Expr) -> str | None:
    unit = c.unit(n)
    if unit not in c.DATE_UNITS:
        return None
    return f"CAST({n.this.sql(D)} + INTERVAL ({c.amount(n, D)}) {unit} AS DATE)"


def _date_diff(n: exp.Expr) -> str | None:
    shift = {"MONDAY": "", "SUNDAY": " + INTERVAL 1 DAY"}.get(c.unit(n) or "")
    if shift is None:
        return None
    return f"DATE_DIFF('WEEK', {n.expression.sql(D)}{shift}, {n.this.sql(D)}{shift})"


def _timestamp_diff(n: exp.Expr) -> str | None:
    # DATE_SUB counts whole units, DATE_DIFF the boundaries crossed.
    unit = c.unit(n)
    return f"DATE_SUB('{unit}', {n.expression.sql(D)}, {n.this.sql(D)})" if unit in c.SECONDS else None


def _bracket(n: exp.Expr) -> str | None:
    if quantile := c.quantile(n):
        # Not quantile_cont: BigQuery returns a value of the column, not one in between.
        return f"QUANTILE_DISC({quantile[0].sql(D)}, {quantile[1]})"
    if every := c.first_of_all(n, D):
        return f"(ARRAY_AGG({every[0]} ORDER BY {every[1]}))[1]"
    if first := c.first_not_null(n):
        value = first.value.sql(D)
        order = f"{first.key.sql(D)} DESC NULLS LAST" if first.descending else f"{first.key.sql(D)} NULLS FIRST"
        return f"(ARRAY_AGG({value} ORDER BY {order}) FILTER (WHERE {value} IS NOT NULL))[1]"
    return None


def _date(n: exp.Expr) -> str | None:
    zone = n.args.get("zone")
    if not isinstance(zone, exp.Literal):
        return None
    # Through EPOCH: right for a TIMESTAMP and for a TIMESTAMPTZ, whatever the session's zone.
    return f"CAST(TO_TIMESTAMP(EPOCH({n.this.sql(D)})) AT TIME ZONE {zone.sql(D)} AS DATE)"


def _initcap(n: exp.Expr) -> str | None:
    if not c.default_initcap(n):
        return None
    words = f"REGEXP_EXTRACT_ALL(LOWER({n.this.sql(D)}), '{c.WORD}+|{c.NOT_WORD}+')"
    return f"ARRAY_TO_STRING(LIST_TRANSFORM({words}, LAMBDA w : UPPER(w[1]) || w[2:]), '')"


def _on_a_day(time: exp.Expr) -> str:
    """DATE_TRUNC and STRFTIME don't take a TIME."""
    return f"DATE '2000-01-01' + {time.sql(D)}"


def _time_format(n: exp.Expr) -> str | None:
    time, pattern = c.formatted_time(n), c.clock(n, {"%H": "%H", "%M": "%M", "%S": "%S"})
    return f"STRFTIME({_on_a_day(time)}, {pattern})" if time is not None and pattern else None


def _bytes(function: str) -> c.Rule:
    return lambda n: f"{function}(ENCODE({text.sql(D)}))" if (text := c.encoded(n)) is not None else None


def _days(n: exp.Expr) -> str | None:
    found = c.days(n)
    if found is None:
        return None
    start, end = (f"CAST({value.sql(D)} AS DATE)" for value in (found.start, found.end))
    return f"CAST(GENERATE_SERIES({start}, {end}, INTERVAL {found.step} DAY) AS DATE[])"


RULES: c.Rules = {
    exp.Format: lambda n: c.printed(n, D, "TEXT"),
    exp.GenerateDateArray: _days,
    exp.Timestamp: lambda n: c.as_timestamp(n, D),
    exp.Datetime: lambda n: (
        # A TIMESTAMP is read in the time zone of the session otherwise.
        f"(({n.this.sql(D)} AT TIME ZONE 'UTC') AT TIME ZONE {n.expression.sql(D)})"
        if isinstance(n.args.get("expression"), exp.Literal)
        else None
    ),
    exp.ArrayToString: lambda n: c.replaced(n, D),
    exp.LowerHex: lambda n: f"LOWER({text})" if (text := _bytes("HEX")(n)) else None,
    exp.TimeToStr: _time_format,
    exp.TimeTrunc: lambda n: (
        f"CAST(DATE_TRUNC('{c.unit(n)}', {_on_a_day(n.this)}) AS TIME)" if c.unit(n) in c.CLOCK_UNITS else None
    ),
    exp.ToBase64: _bytes("TO_BASE64"),
    exp.Bracket: _bracket,
    exp.Date: _date,
    exp.DateAdd: _date_add,
    exp.DateDiff: _date_diff,
    exp.DateSub: _date_add,
    exp.DateTrunc: _date_trunc,
    exp.Extract: lambda n: {
        "DATE": f"CAST({n.expression.sql(D)} AS DATE)",
        # From Sunday, and 0 before the first one.
        "WEEK": f"CAST(STRFTIME({n.expression.sql(D)}, '%U') AS BIGINT)",
    }.get(n.name.upper()),
    exp.Substring: lambda n: c.from_the_first(n, D),
    exp.GroupConcat: lambda n: c.with_default_separator(n).sql(D),
    exp.Initcap: _initcap,
    exp.TimestampDiff: _timestamp_diff,
    # TO_TIMESTAMP returns a TIMESTAMPTZ.
    exp.UnixToTime: lambda n: None if n.args.get("scale") else f"MAKE_TIMESTAMP({n.this.sql(D)} * 1000000)",
}
