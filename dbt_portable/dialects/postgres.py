"""PostgreSQL. `safe_cast` needs version 16 or later (PG_INPUT_IS_VALID)."""

from __future__ import annotations

from sqlglot import exp

from dbt_portable.dialects import common as c
from dbt_portable.sql_detector import generate

D = "postgres"
_SAFE_TYPES = {"BIGINT": "bigint", "DOUBLE": "numeric", "DATE": "date", "DECIMAL": "numeric(28,6)"}
_SAFE_TYPES |= dict.fromkeys(("TIMESTAMP", "TIMESTAMPTZ", "DATETIME"), "timestamp")


def _date_trunc(n: exp.Expr) -> str | None:
    unit, date = c.unit(n), n.this.sql(D)
    if unit == "MONDAY":
        return f"CAST(DATE_TRUNC('WEEK', {date}) AS DATE)"
    if unit == "SUNDAY":
        return f"CAST(DATE_TRUNC('WEEK', {date} + INTERVAL '1 DAY') - INTERVAL '1 DAY' AS DATE)"
    return f"CAST(DATE_TRUNC('{unit}', {date}) AS DATE)" if unit in c.DATE_UNITS - {"WEEK"} else None


def _date_add(n: exp.Expr) -> str | None:
    unit, step = c.unit(n), "3 MONTH"
    if unit not in c.DATE_UNITS:
        return None
    step = step if unit == "QUARTER" else f"1 {unit}"
    return f"CAST({n.this.sql(D)} + {c.amount(n, D)} * INTERVAL '{step}' AS DATE)"


def _date_diff(n: exp.Expr) -> str | None:
    shift = {"MONDAY": "", "SUNDAY": " + INTERVAL '1 DAY'"}.get(c.unit(n) or "")
    if shift is None:
        return _boundaries(n)
    end, start = (f"CAST(DATE_TRUNC('WEEK', {v.sql(D)}{shift}) AS DATE)" for v in (n.this, n.expression))
    return f"(({end} - {start}) / 7)"


def _timestamp_diff(n: exp.Expr) -> str | None:
    unit = c.unit(n)
    if unit not in c.SECONDS:
        return None
    seconds = f"EXTRACT(EPOCH FROM ({n.this.sql(D)} - {n.expression.sql(D)}))"
    return f"CAST(TRUNC({seconds} / {c.SECONDS[unit]}) AS BIGINT)"


def _bracket(n: exp.Expr) -> str | None:
    if quantile := c.quantile(n):
        return f"PERCENTILE_DISC({quantile[1]}) WITHIN GROUP (ORDER BY {quantile[0].sql(D)})"
    if item := c.split_item(n):
        text, separator, k = item[0].sql(D), item[1].sql(D), item[2]
        # An empty text splits into no item there, into one empty item on BigQuery.
        return f"SPLIT_PART({text}, {separator}, 1)" if k == 0 else f"(STRING_TO_ARRAY({text}, {separator}))[{k + 1}]"
    if found := c.last_item(n):
        return f"SPLIT_PART({found[0].sql(D)}, {found[1].sql(D)}, -1)"
    if every := c.first_of_all(n, D):
        return f"(ARRAY_AGG({every[0]} ORDER BY {every[1]}))[1]"
    if first := c.first_not_null(n):
        value = first.value.sql(D)
        order = f"{first.key.sql(D)} DESC NULLS LAST" if first.descending else f"{first.key.sql(D)} NULLS FIRST"
        return f"(ARRAY_AGG({value} ORDER BY {order}) FILTER (WHERE {value} IS NOT NULL))[1]"
    return None


def _array_length(n: exp.Expr) -> str | None:
    split = n.this
    if not isinstance(split, exp.Split) or not isinstance(split.expression, exp.Literal) or not split.expression.name:
        return None
    text, size = split.this.sql(D), len(split.expression.name)
    removed = f"LENGTH({text}) - LENGTH(REPLACE({text}, {split.expression.sql(D)}, ''))"
    return f"({removed} + 1)" if size == 1 else f"(({removed}) / {size} + 1)"


def _json(n: exp.Expr) -> str | None:
    keys = c.json_keys(n)
    if keys is None:
        return None
    text, path = f"CAST({n.this.sql(D)} AS JSON)", "{" + ",".join(keys) + "}"
    return f"CASE WHEN JSON_TYPEOF({text} #> '{path}') NOT IN ('object', 'array') THEN {text} #>> '{path}' END"


def _date(n: exp.Expr) -> str | None:
    zone = n.args.get("zone")
    if not isinstance(zone, exp.Literal):
        return None
    # Through EPOCH: right for a TIMESTAMP and for a TIMESTAMPTZ, whatever the session's zone.
    return f"CAST(TO_TIMESTAMP(EXTRACT(EPOCH FROM {n.this.sql(D)})) AT TIME ZONE {zone.sql(D)} AS DATE)"


def _safe_cast(n: exp.Expr) -> str | None:
    kind = _SAFE_TYPES.get(n.args["to"].this.name) if not n.args["to"].expressions else None
    value = n.this.sql(D)
    return f"CASE WHEN PG_INPUT_IS_VALID(CAST({value} AS TEXT), '{kind}') THEN CAST({value} AS {kind}) END" if kind else None


def _time_diff(n: exp.Expr) -> str | None:
    unit = c.unit(n)
    if unit not in c.CLOCK_UNITS:
        return None
    end, start = (f"DATE_TRUNC('{unit}', {v.sql(D)})" for v in (n.this, n.expression))  # the boundaries crossed
    return f"CAST(EXTRACT(EPOCH FROM {end} - {start}) / {c.SECONDS[unit]} AS BIGINT)"


def _parse_time(n: exp.Expr) -> str | None:
    pattern = c.clock(n, {"%H": "HH24", "%M": "MI", "%S": "SS"})
    return f"CAST(TO_TIMESTAMP({n.this.sql(D)}, {pattern}) AS TIME)" if pattern else None


def _to_base64(n: exp.Expr) -> str | None:
    text = c.encoded(n)  # a line break every 76 characters there
    return f"REPLACE(ENCODE(CONVERT_TO({text.sql(D)}, 'UTF8'), 'base64'), CHR(10), '')" if text is not None else None


def _to_hex(n: exp.Expr) -> str | None:
    if (plain := c.encoded(n)) is not None:
        return f"ENCODE(CONVERT_TO({plain.sql(D)}, 'UTF8'), 'hex')"
    text = c.hashed(n)
    return f"ENCODE(SHA256(CONVERT_TO({text.sql(D)}, 'UTF8')), 'hex')" if text is not None else None


def _substring(n: exp.Expr) -> str | None:
    start = n.args.get("start")
    if first := c.from_the_first(n, D):
        return first
    if not isinstance(start, exp.Neg) or n.args.get("length"):
        return None
    return f"RIGHT({n.this.sql(D)}, {start.this.sql(D)})"  # a negative start is before the text there


def _initcap(n: exp.Expr) -> str | None:
    if not c.default_initcap(n):
        return None
    # An apostrophe ends a word there: a letter (U+02BC) stands for it meanwhile.
    letter = "U&'\\02BC'"
    quote = "''''"
    return f"REPLACE(INITCAP(REPLACE({n.this.sql(D)}, {quote}, {letter})), {letter}, {quote})"


def _parse_timestamp(n: exp.Expr) -> str | None:
    call = generate(n, D)
    # TO_TIMESTAMP returns a TIMESTAMPTZ, read in the session's zone: back to what was written.
    return f"CAST({call} AS TIMESTAMP)" if call and isinstance(n.args.get("format"), exp.Literal) else None


def _week(day: exp.Expr) -> str:
    """From Sunday, and 0 before the first one. `WEEK` counts from Monday there."""
    return "CAST(FLOOR((EXTRACT(DOY FROM {0}) + 6 - EXTRACT(DOW FROM {0})) / 7) AS BIGINT)".format(day.sql(D))


def _boundaries(n: exp.Expr) -> str | None:
    """`date_part` gives a double, which a contract on an integer refuses."""
    per_year = {"YEAR": 1, "QUARTER": 4, "MONTH": 12}.get(c.unit(n) or "")
    if per_year is None:
        return None
    end, start = n.this.sql(D), n.expression.sql(D)
    parts = [f"(EXTRACT(YEAR FROM {end}) - EXTRACT(YEAR FROM {start}))" + (f" * {per_year}" if per_year > 1 else "")]
    if per_year > 1:
        parts.append(f"EXTRACT({c.unit(n)} FROM {end}) - EXTRACT({c.unit(n)} FROM {start})")
    return f"CAST({' + '.join(parts)} AS BIGINT)"


def _days(n: exp.Expr) -> str | None:
    found = c.days(n)
    if found is None:
        return None
    start, end = (f"CAST({value.sql(D)} AS TIMESTAMP)" for value in (found.start, found.end))
    series = f"GENERATE_SERIES({start}, {end}, INTERVAL '{found.step} DAY')"
    return f"ARRAY(SELECT CAST(_day AS DATE) FROM {series} AS _days(_day))"  # nosec B608


def _string_agg(n: exp.Expr) -> str | None:
    if found := c.distinct_texts(n, D):
        return f"STRING_AGG(DISTINCT {found[0]}, {found[1]} ORDER BY {found[0]})"
    return c.with_default_separator(n).sql(D)


RULES: c.Rules = {
    exp.Format: lambda n: c.printed(n, D, "TEXT"),
    exp.GenerateDateArray: _days,
    exp.Timestamp: lambda n: c.as_timestamp(n, D),
    exp.ArrayToString: lambda n: c.replaced(n, D),
    # NUMERIC has no limit there.
    exp.Cast: lambda n: (
        f"CAST({n.this.sql(D)} AS NUMERIC)"
        if n.args["to"].this == exp.DataType.Type.BIGDECIMAL and not n.args["to"].expressions
        else None
    ),
    exp.ParseTime: _parse_time,
    exp.TimeAdd: lambda n: (
        f"({n.this.sql(D)} + {c.amount(n, D)} * INTERVAL '1 {c.unit(n)}')" if c.unit(n) in c.CLOCK_UNITS else None
    ),
    exp.TimeDiff: _time_diff,
    exp.TimeTrunc: lambda n: (
        f"CAST(DATE_TRUNC('{c.unit(n)}', {n.this.sql(D)}) AS TIME)" if c.unit(n) in c.CLOCK_UNITS else None
    ),
    exp.ToBase64: _to_base64,
    exp.ApproxDistinct: lambda n: f"COUNT(DISTINCT {n.this.sql(D)})",
    exp.ArraySize: _array_length,
    exp.Bracket: _bracket,
    exp.Contains: lambda n: f"(STRPOS({n.this.sql(D)}, {n.expression.sql(D)}) > 0)",
    exp.Date: _date,
    exp.DateAdd: _date_add,
    exp.DateDiff: _date_diff,
    exp.DateSub: _date_add,
    exp.DateTrunc: _date_trunc,
    exp.EndsWith: lambda n: f"(RIGHT({n.this.sql(D)}, LENGTH({n.expression.sql(D)})) = {n.expression.sql(D)})",
    exp.Datetime: lambda n: (
        f"(TO_TIMESTAMP(EXTRACT(EPOCH FROM {n.this.sql(D)})) AT TIME ZONE {n.expression.sql(D)})"
        if isinstance(n.expression, exp.Literal)
        else None
    ),
    exp.DatetimeTrunc: lambda n: (
        f"DATE_TRUNC('{c.unit(n)}', {n.this.sql(D)})" if c.unit(n) in {*c.SECONDS, *c.DATE_UNITS} - {"WEEK"} else None
    ),
    exp.TimeToStr: lambda n: f"LPAD({_week(d)}::TEXT, 2, '0')" if (d := c.date_of_its_week(n)) else None,
    exp.Extract: lambda n: {
        "DAYOFYEAR": f"EXTRACT(DOY FROM {n.expression.sql(D)})",
        "DATE": f"CAST({n.expression.sql(D)} AS DATE)",
        "WEEK": _week(n.expression),
    }.get(n.name.upper()),
    exp.Greatest: lambda n: c.null_if_any(n, D),
    exp.Least: lambda n: c.null_if_any(n, D),
    exp.GroupConcat: _string_agg,
    exp.Initcap: _initcap,
    exp.IgnoreNulls: lambda n: c.filtered_array(n, D),
    exp.JSONExtractScalar: _json,
    exp.LowerHex: _to_hex,
    exp.MD5: lambda n: f"MD5({n.this.sql(D)})",
    exp.RegexpExtract: lambda n: (
        None
        if n.args.get("position") or n.args.get("occurrence")
        else f"SUBSTRING({n.this.sql(D)} FROM {n.expression.sql(D)})"
    ),
    # ROUND(double precision, n) doesn't exist there, and ROUND(double precision) gives 2 for 2.5.
    exp.Round: lambda n: (
        f"ROUND(CAST({n.this.sql(D)} AS NUMERIC){', ' + n.args['decimals'].sql(D) if n.args.get('decimals') else ''})"
    ),
    # NUMERIC rather than DOUBLE PRECISION, so that ROUND(..., n) accepts the result.
    exp.SafeDivide: lambda n: f"(CAST({n.this.sql(D)} AS NUMERIC) / NULLIF({n.expression.sql(D)}, 0))",
    exp.ParseDatetime: lambda n: _parse_timestamp(c.to_timestamp_node(n)),
    # An empty text splits into no item there, into one empty item on BigQuery.
    exp.Split: lambda n: (
        f"CASE WHEN {n.this.sql(D)} = '' THEN ARRAY[''] ELSE STRING_TO_ARRAY({n.this.sql(D)}, {n.expression.sql(D)}) END"
        if isinstance(n.expression, exp.Literal)
        else None
    ),
    exp.StrToTime: _parse_timestamp,
    exp.Substring: _substring,
    exp.TimestampDiff: _timestamp_diff,
    exp.TryCast: _safe_cast,
    exp.UnixMillis: lambda n: f"CAST(FLOOR(EXTRACT(EPOCH FROM {n.this.sql(D)}) * 1000) AS BIGINT)",
    exp.UnixToTime: lambda n: (
        f"(TO_TIMESTAMP({n.this.sql(D)} / 1000.0) AT TIME ZONE 'UTC')"
        if c.milliseconds(n)
        else None
        if n.args.get("scale")
        else f"(TO_TIMESTAMP({n.this.sql(D)}) AT TIME ZONE 'UTC')"
    ),
    exp.UnixSeconds: lambda n: f"CAST(FLOOR(EXTRACT(EPOCH FROM {n.this.sql(D)})) AS BIGINT)",
}
