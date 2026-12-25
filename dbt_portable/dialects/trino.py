"""Trino, with Iceberg tables."""

from __future__ import annotations

from sqlglot import exp

from dbt_portable.dialects import common as c

D = "trino"
_CLOCK = {"%H": "%H", "%M": "%i", "%S": "%s"}


def _date_trunc(n: exp.Expr) -> str | None:
    unit, date = c.unit(n), n.this.sql(D)
    if unit == "MONDAY":
        return f"DATE_TRUNC('WEEK', {date})"
    if unit == "SUNDAY":
        return f"DATE_ADD('DAY', -1, DATE_TRUNC('WEEK', DATE_ADD('DAY', 1, {date})))"
    return None


def _date_diff(n: exp.Expr) -> str | None:
    shift = {"MONDAY": 0, "SUNDAY": 1}.get(c.unit(n) or "")
    if shift is None:
        return None
    end, start = (f"DATE_TRUNC('WEEK', DATE_ADD('DAY', {shift}, {v.sql(D)}))" for v in (n.this, n.expression))
    return f"(DATE_DIFF('DAY', {start}, {end}) / 7)"


def _add(n: exp.Expr) -> str | None:
    unit = c.unit(n)
    return f"DATE_ADD('{unit}', {c.amount(n, D)}, {n.this.sql(D)})" if unit in {*c.SECONDS, *c.DATE_UNITS} else None


def _bracket(n: exp.Expr) -> str | None:
    if quantile := c.quantile(n):
        return f"APPROX_PERCENTILE({quantile[0].sql(D)}, {quantile[1]})"
    if found := c.last_item(n):
        return f"ELEMENT_AT(SPLIT({found[0].sql(D)}, {found[1].sql(D)}), -1)"
    if every := c.first_of_all(n, D):
        return f"ELEMENT_AT(ARRAY_AGG({every[0]} ORDER BY {every[1]}), 1)"
    if first := c.first_not_null(n):
        value = first.value.sql(D)
        order = f"{first.key.sql(D)} DESC NULLS LAST" if first.descending else f"{first.key.sql(D)} NULLS FIRST"
        return f"ELEMENT_AT(ARRAY_AGG({value} ORDER BY {order}) FILTER (WHERE {value} IS NOT NULL), 1)"
    return None


def _string_agg(n: exp.Expr) -> str | None:
    if found := c.distinct_texts(n, D):
        texts = f"ARRAY_AGG(DISTINCT {found[0]}) FILTER (WHERE {found[0]} IS NOT NULL)"
        return f"ARRAY_JOIN(ARRAY_SORT({texts}), {found[1]})"
    parts = c.text_list(n, D)
    if parts is None or parts.key is not None:
        return None
    value = parts.value.sql(D)
    # LISTAGG requires an order.
    return f"ARRAY_JOIN(ARRAY_AGG({value}) FILTER (WHERE {value} IS NOT NULL), {parts.separator})"


def _date(n: exp.Expr) -> str | None:
    zone = n.args.get("zone")
    if not isinstance(zone, exp.Literal):
        return None
    return f"CAST(WITH_TIMEZONE({n.this.sql(D)}, 'UTC') AT TIME ZONE {zone.sql(D)} AS DATE)"


def _time_diff(n: exp.Expr) -> str | None:
    # DATE_DIFF counts whole units, BigQuery the boundaries crossed.
    unit = c.unit(n)
    if unit not in c.CLOCK_UNITS:
        return None
    start, end = (f"DATE_TRUNC('{unit}', {v.sql(D)})" for v in (n.expression, n.this))
    return f"DATE_DIFF('{unit}', {start}, {end})"


def _week(day: exp.Expr) -> str:
    """From Sunday, and 0 before the first one. `WEEK` counts from Monday there."""
    return "((DAY_OF_YEAR({0}) + 6 - DAY_OF_WEEK({0}) % 7) / 7)".format(day.sql(D))


def _time_format(n: exp.Expr) -> str | None:
    if day := c.date_of_its_week(n):
        return f"LPAD(CAST({_week(day)} AS VARCHAR), 2, '0')"
    time, pattern = c.formatted_time(n), c.clock(n, _CLOCK)
    return f"DATE_FORMAT(CAST({time.sql(D)} AS TIMESTAMP), {pattern})" if time is not None and pattern else None


def _parse_time(n: exp.Expr) -> str | None:
    pattern = c.clock(n, _CLOCK)
    return f"CAST(DATE_PARSE({n.this.sql(D)}, {pattern}) AS TIME)" if pattern else None


def _to_hex(n: exp.Expr) -> str | None:
    if (plain := c.encoded(n)) is not None:
        return f"LOWER(TO_HEX(TO_UTF8({plain.sql(D)})))"
    text = c.hashed(n)
    return f"LOWER(TO_HEX(SHA256(TO_UTF8({text.sql(D)}))))" if text is not None else None


def _initcap(n: exp.Expr) -> str | None:
    if not c.default_initcap(n):
        return None
    return f"REGEXP_REPLACE(LOWER({n.this.sql(D)}), '({c.WORD})({c.WORD}*)', x -> UPPER(x[1]) || x[2])"


def _safe_cast(n: exp.Expr) -> str | None:
    to = n.args["to"]
    if to.this != exp.DataType.Type.DECIMAL or to.expressions:
        return None
    # A DECIMAL has no decimals by default, and isn't read from a text with spaces around it.
    return f"TRY_CAST(TRIM(CAST({n.this.sql(D)} AS VARCHAR)) AS DECIMAL(28, 6))"


def _epoch(n: exp.Expr) -> str:
    # A TIMESTAMP is read in the time zone of the session otherwise.
    return f"TO_UNIXTIME(WITH_TIMEZONE({n.this.sql(D)}, 'UTC'))"


def _days(n: exp.Expr) -> str | None:
    found = c.days(n)
    if found is None:
        return None
    start, end = (f"CAST({value.sql(D)} AS DATE)" for value in (found.start, found.end))
    # SEQUENCE refuses an end before its start.
    return f"IF({end} < {start}, ARRAY[], SEQUENCE({start}, {end}, INTERVAL '{found.step}' DAY))"


RULES: c.Rules = {
    exp.Format: lambda n: c.printed(n, D, "VARCHAR"),
    exp.GenerateDateArray: _days,
    exp.Timestamp: lambda n: c.as_timestamp(n, D),
    exp.ArrayToString: lambda n: c.replaced(n, D),
    exp.ParseTime: _parse_time,
    exp.TimeAdd: lambda n: f"DATE_ADD('{c.unit(n)}', {c.amount(n, D)}, {n.this.sql(D)})" if c.unit(n) in c.CLOCK_UNITS else None,
    exp.TimeDiff: _time_diff,
    exp.TimeToStr: _time_format,
    exp.TimeTrunc: lambda n: f"DATE_TRUNC('{c.unit(n)}', {n.this.sql(D)})" if c.unit(n) in c.CLOCK_UNITS else None,
    exp.Bracket: _bracket,
    exp.Contains: lambda n: f"(STRPOS({n.this.sql(D)}, {n.expression.sql(D)}) > 0)",
    exp.Date: _date,
    exp.DateAdd: _add,
    exp.DateDiff: _date_diff,
    exp.DateSub: _add,
    exp.DateTrunc: _date_trunc,
    exp.Datetime: lambda n: (
        f"CAST(WITH_TIMEZONE({n.this.sql(D)}, 'UTC') AT TIME ZONE {n.expression.sql(D)} AS TIMESTAMP(6))"
        if isinstance(n.expression, exp.Literal)
        else None
    ),
    exp.DatetimeAdd: _add,
    exp.DatetimeSub: _add,
    exp.DatetimeTrunc: lambda n: (
        f"DATE_TRUNC('{c.unit(n)}', {n.this.sql(D)})" if c.unit(n) in {*c.SECONDS, *c.DATE_UNITS} - {"WEEK"} else None
    ),
    exp.Extract: lambda n: {
        "DAYOFYEAR": f"DAY_OF_YEAR({n.expression.sql(D)})",
        "DATE": f"CAST({n.expression.sql(D)} AS DATE)",
        "WEEK": _week(n.expression),
    }.get(n.name.upper()),
    exp.GroupConcat: _string_agg,
    exp.Substring: lambda n: c.from_the_first(n, D),
    exp.Initcap: _initcap,
    exp.IgnoreNulls: lambda n: c.filtered_array(n, D),
    exp.LowerHex: _to_hex,
    exp.ParseDatetime: lambda n: (
        c.to_timestamp_node(n).sql(D) if isinstance(n.args.get("format"), exp.Literal) else None
    ),
    exp.MD5: lambda n: f"LOWER(TO_HEX(MD5(TO_UTF8({n.this.sql(D)}))))",
    exp.TimestampAdd: _add,
    exp.TimestampSub: _add,
    exp.TryCast: _safe_cast,
    exp.UnixMillis: lambda n: f"CAST(FLOOR({_epoch(n)} * 1000) AS BIGINT)",
    exp.UnixToTime: lambda n: (
        f"CAST(FROM_UNIXTIME({n.this.sql(D)} / 1000e0, 'UTC') AS TIMESTAMP(6))"
        if c.milliseconds(n)
        else None
        if n.args.get("scale")
        else f"CAST(FROM_UNIXTIME({n.this.sql(D)}, 'UTC') AS TIMESTAMP(6))"
    ),
    exp.UnixSeconds: lambda n: f"CAST(FLOOR({_epoch(n)}) AS BIGINT)",
}
