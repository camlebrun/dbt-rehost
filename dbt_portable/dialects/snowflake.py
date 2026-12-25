"""Snowflake. Only an emulator executes these: the comments say what its documentation adds."""

from __future__ import annotations

import re

from sqlglot import exp

from dbt_portable.dialects import common as c
from dbt_portable.sql_detector import format_text, generate

D = "snowflake"
_CLOCK = {"%H": "HH24", "%M": "MI", "%S": "SS"}
_DATETIME = {**_CLOCK, "%Y": "YYYY", "%m": "MM", "%d": "DD"}
_DATETIME_FORMAT = re.compile(r"(?:%[YmdHMS]|[:. /-]|(?<=%d)T(?=%H))+")
#: Directives with what separates them, or what holds letters.
_DIRECTIVES_OR_TEXT = re.compile(r"%[-EO]?.(?:[^%\w]*%[-EO]?.)*|[^%]+")


def _date_trunc(n: exp.Expr) -> str | None:
    unit, date = c.unit(n), n.this.sql(D)
    # DATE_TRUNC('WEEK') depends on the account's WEEK_START.
    if unit == "MONDAY":
        return f"TO_DATE(DATEADD(DAY, 1 - DAYOFWEEKISO({date}), {date}))"
    if unit == "SUNDAY":
        return f"TO_DATE(DATEADD(DAY, -MOD(DAYOFWEEKISO({date}), 7), {date}))"
    return f"TO_DATE(DATE_TRUNC('{unit}', {date}))" if unit in c.DATE_UNITS - {"WEEK"} else None


def _date_add(n: exp.Expr) -> str | None:
    unit = c.unit(n)
    return f"TO_DATE(DATEADD({unit}, {c.amount(n, D)}, {n.this.sql(D)}))" if unit in c.DATE_UNITS else None


def _date_diff(n: exp.Expr) -> str | None:
    shift = {"MONDAY": 0, "SUNDAY": 1}.get(c.unit(n) or "")
    if shift is None:
        return None
    # Weeks since Monday 1900-01-01, so that WEEK_START doesn't matter.
    end, start = (f"FLOOR((DATEDIFF(DAY, '1900-01-01', {v.sql(D)}) + {shift}) / 7)" for v in (n.this, n.expression))
    return f"({end} - {start})"


def _timestamp_add(n: exp.Expr) -> str | None:
    unit = c.unit(n)
    return f"DATEADD({unit}, {c.amount(n, D)}, {n.this.sql(D)})" if unit in c.SECONDS else None


def _timestamp_diff(n: exp.Expr) -> str | None:
    # TIMESTAMPDIFF counts the boundaries crossed, BigQuery whole units.
    unit = c.unit(n)
    if unit not in c.SECONDS:
        return None
    return f"TRUNC(TIMESTAMPDIFF(MICROSECOND, {n.expression.sql(D)}, {n.this.sql(D)}) / {c.SECONDS[unit] * 1_000_000})"


def _bracket(n: exp.Expr) -> str | None:
    if quantile := c.quantile(n):
        return f"PERCENTILE_DISC({quantile[1]}) WITHIN GROUP (ORDER BY {quantile[0].sql(D)})"
    if item := c.split_item(n):
        # An array holds VARIANTs: without the cast, the text keeps its double quotes.
        return f"CAST(SPLIT({item[0].sql(D)}, {item[1].sql(D)})[{item[2]}] AS VARCHAR)"
    if found := c.last_item(n):
        return f"SPLIT_PART({found[0].sql(D)}, {found[1].sql(D)}, -1)"
    if first := c.first_not_null(n):
        value, function = first.value.sql(D), "MAX_BY" if first.descending else "MIN_BY"
        return f"{function}({value}, IFF({value} IS NULL, NULL, {first.key.sql(D)}))"
    return None


def _string_agg(n: exp.Expr) -> str | None:
    if found := c.distinct_texts(n, D):
        texts = f"LISTAGG(DISTINCT {found[0]}, {found[1]}) WITHIN GROUP (ORDER BY {found[0]})"
        return f"IFF(COUNT({found[0]}) > 0, {texts}, NULL)"
    parts = c.text_list(n, D)
    if parts is None:
        return None
    # With only NULLs, LISTAGG returns an empty text where BigQuery returns NULL.
    return f"IFF(COUNT({parts.value.sql(D)}) > 0, {c.with_default_separator(n).sql(D)}, NULL)"


def _array_agg(n: exp.Expr) -> str | None:
    values = c.all_not_null(n)  # ARRAY_AGG leaves NULLs out there
    if values is None:
        return None
    order = f"{values.key.sql(D)} {'DESC NULLS LAST' if values.descending else 'NULLS FIRST'}"
    return f"ARRAY_AGG({values.value.sql(D)}) WITHIN GROUP (ORDER BY {order})"


def _json(n: exp.Expr) -> str | None:
    keys = c.json_keys(n)
    if keys is None:
        return None
    text, path = n.this.sql(D), ".".join(keys)
    # An object or an array starts with a bracket, a text with its quote.
    kind = f"LEFT(TO_JSON(GET_PATH(PARSE_JSON({text}), '{path}')), 1)"
    return f"IFF({kind} IN ('{{', '['), NULL, JSON_EXTRACT_PATH_TEXT({text}, '{path}'))"


def _date(n: exp.Expr) -> str | None:
    zone = n.args.get("zone")
    if zone is None:
        return f"TO_DATE({n.this.sql(D)})" if n.this and not n.expressions else None
    return f"TO_DATE(CONVERT_TIMEZONE('UTC', {zone.sql(D)}, {n.this.sql(D)}))" if isinstance(zone, exp.Literal) else None


def _parse_date(n: exp.Expr) -> str | None:
    call = generate(n, D) or ""
    return f"TO_{call}" if call.startswith("DATE(") and isinstance(n.args.get("format"), exp.Literal) else None


def _time_trunc(n: exp.Expr) -> str | None:
    units = ["HOUR", "MINUTE", "SECOND"]
    if c.unit(n) not in units:
        return None
    kept = units[: units.index(c.unit(n) or "") + 1]
    return f"TIME_FROM_PARTS({', '.join(f'{u}({n.this.sql(D)})' if u in kept else '0' for u in units)})"


def _around_the_text(n: exp.Expr) -> str | None:
    """`FORMAT_DATE('Day %d', d)`: the emulator prints the quotes of `"Day"`, so the text stays out of the format."""
    pattern = n.args.get("format")
    if not isinstance(pattern, exp.Literal) or c.formatted_time(n) is not None or not format_text(pattern.name):
        return None
    pieces = []
    for piece in _DIRECTIVES_OR_TEXT.findall(pattern.name):
        if piece[0] != "%":
            pieces.append(exp.Literal.string(piece).sql(D))
            continue
        part = n.copy()
        part.set("format", exp.Literal.string(piece))
        pieces.append(generate(part, D) or "")
    return f"CONCAT({', '.join(pieces)})" if len(pieces) > 1 and all(pieces) else None


def _time_format(n: exp.Expr) -> str | None:
    if text := _around_the_text(n):
        return text
    time, pattern = c.formatted_time(n), c.clock(n, _CLOCK)
    if time is None or not pattern:
        return None
    return f"TO_CHAR(TIMESTAMP_FROM_PARTS(TO_DATE('2000-01-01'), {time.sql(D)}), {pattern})"


def _parse_time(n: exp.Expr) -> str | None:
    pattern = c.clock(n, _CLOCK)
    return f"TO_TIME({n.this.sql(D)}, {pattern})" if pattern else None


def _parse_datetime(n: exp.Expr) -> str | None:
    text = n.args.get("format")
    if not isinstance(text, exp.Literal) or not _DATETIME_FORMAT.fullmatch(text.name):
        return None
    pattern = re.sub("%[A-Za-z]", lambda m: _DATETIME[m.group(0)], text.name.replace("T", '"T"'))
    return f"TO_TIMESTAMP_NTZ({n.this.sql(D)}, '{pattern}')"


def _ltrim(n: exp.Expr) -> str | None:
    found = c.leading(n)
    # LTRIM(s, 'H') exists there, but the emulator ignores its second argument: this one was executed.
    return f"REGEXP_REPLACE({found[0].sql(D)}, '^[{found[1]}]+', '')" if found else None


def _to_base64(n: exp.Expr) -> str | None:
    text = c.encoded(n)
    return f"BASE64_ENCODE(TO_BINARY({text.sql(D)}, 'UTF-8'))" if text is not None else None


def _to_hex(n: exp.Expr) -> str | None:
    if (plain := c.encoded(n)) is not None:
        return f"LOWER(HEX_ENCODE({plain.sql(D)}))"
    text = c.hashed(n)
    return f"SHA2({text.sql(D)}, 256)" if text is not None else None


def _safe_cast(n: exp.Expr) -> str | None:
    return f"TRY_CAST({n.this.sql(D)} AS DOUBLE)" if n.args["to"].this == exp.DataType.Type.DOUBLE else None


RULES: c.Rules = {
    exp.Format: lambda n: c.printed(n, D, "VARCHAR"),
    exp.Timestamp: lambda n: c.as_timestamp(n, D),
    exp.ArrayToString: lambda n: c.replaced(n, D),
    exp.ParseDatetime: _parse_datetime,
    exp.ParseTime: _parse_time,
    exp.TimeToStr: _time_format,
    exp.TimeTrunc: _time_trunc,
    exp.ToBase64: _to_base64,
    exp.Trim: _ltrim,
    exp.Bracket: _bracket,
    # TIMESTAMP depends on the account's TIMESTAMP_TYPE_MAPPING.
    exp.Cast: lambda n: (
        f"CAST({n.this.sql(D)} AS TIMESTAMP_NTZ)" if n.args["to"].this == exp.DataType.Type.TIMESTAMPTZ else None
    ),
    exp.Date: _date,
    exp.DateAdd: _date_add,
    exp.DateDiff: _date_diff,
    exp.DateSub: _date_add,
    exp.DateTrunc: _date_trunc,
    exp.Datetime: lambda n: (
        f"CONVERT_TIMEZONE('UTC', {n.expression.sql(D)}, {n.this.sql(D)})" if isinstance(n.expression, exp.Literal) else None
    ),
    exp.Extract: lambda n: {
        "DATE": f"CAST({n.expression.sql(D)} AS DATE)",
        # From Sunday, and 0 before the first one.
        "WEEK": f"CAST(FLOOR((DAYOFYEAR({n.expression.sql(D)}) + 6 - DAYOFWEEK({n.expression.sql(D)})) / 7) AS BIGINT)",
    }.get(n.name.upper()),
    exp.Substring: lambda n: c.from_the_first(n, D),
    exp.GroupConcat: _string_agg,
    exp.IgnoreNulls: _array_agg,
    exp.JSONExtractScalar: _json,
    exp.LowerHex: _to_hex,
    exp.MD5: lambda n: f"MD5({n.this.sql(D)})",
    # REGEXP_LIKE must match the whole text there.
    exp.RegexpLike: lambda n: f"(REGEXP_INSTR({n.this.sql(D)}, {n.expression.sql(D)}) > 0)",
    exp.StrToDate: _parse_date,
    exp.TimestampAdd: _timestamp_add,
    exp.TimestampDiff: _timestamp_diff,
    exp.TimestampSub: _timestamp_add,
    exp.TryCast: _safe_cast,
    exp.TimeDiff: lambda n: (
        f"DATEDIFF('{c.unit(n)}', {n.expression.sql(D)}, {n.this.sql(D)})" if c.unit(n) in ("SECOND", "MINUTE", "HOUR") else None
    ),
    exp.UnixMillis: lambda n: f"DATE_PART(EPOCH_MILLISECOND, {n.this.sql(D)})",
    exp.UnixSeconds: lambda n: f"DATE_PART(EPOCH_SECOND, {n.this.sql(D)})",
    exp.UnixToTime: lambda n: None if n.args.get("scale") else f"TO_TIMESTAMP_NTZ({n.this.sql(D)})",
}
