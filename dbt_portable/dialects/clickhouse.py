"""ClickHouse. Its text functions count bytes unless their name ends in UTF8, its tests return
0 or 1 instead of a Bool, and several return '' or 0 where BigQuery returns NULL."""

from __future__ import annotations

from sqlglot import exp

from dbt_portable.dialects import common as c
from dbt_portable.sql_detector import wider_dates

D = "clickhouse"
# %M is the month's name there, and %S isn't known by every version.
_FORMAT = {"%Y": "%Y", "%m": "%m", "%d": "%d", "%H": "%H", "%M": "%i", "%S": "%s"}


def _call(name: str) -> c.Rule:
    return lambda n: f"{name}({n.this.sql(D)})"


def _call2(name: str) -> c.Rule:
    return lambda n: f"{name}({n.this.sql(D)}, {n.expression.sql(D)})"


def _test(name: str) -> c.Rule:
    return lambda n: f"toBool({name}({n.this.sql(D)}, {n.expression.sql(D)}))"


def _week(date: str, start: str) -> str:
    days = f"toDayOfWeek({date}) - 1" if start == "MONDAY" else f"toDayOfWeek({date}) % 7"
    return f"({date} - ({days}))"


def _date_trunc(n: exp.Expr) -> str | None:
    unit = c.unit(n)
    return _week(n.this.sql(D), unit) if unit in ("MONDAY", "SUNDAY") else _first_day(n.this.sql(D), unit)


def _first_day(date: str, unit: str | None) -> str | None:
    """dateTrunc gives a Date, which starts in 1970."""
    month = {"MONTH": f"toMonth({date})", "QUARTER": f"toQuarter({date}) * 3 - 2", "YEAR": "1"}.get(unit or "")
    return f"makeDate32(toYear({date}), {month}, 1)" if month else None


def _last_day(n: exp.Expr) -> str | None:
    if (c.unit(n) or "MONTH") != "MONTH":
        return None
    return f"addDays(addMonths({_first_day(n.this.sql(D), 'MONTH')}, 1), -1)"


def _date(n: exp.Expr) -> str | None:
    zone = n.args.get("zone")
    if n.expressions or not n.this or (zone is not None and not isinstance(zone, exp.Literal)):
        return None
    return f"toDate32({n.this.sql(D)}{', ' + zone.sql(D) if zone is not None else ''})"


def _date_diff(n: exp.Expr) -> str | None:
    unit = c.unit(n)
    if unit not in ("MONDAY", "SUNDAY"):
        return None
    return f"intDiv(dateDiff('day', {_week(n.expression.sql(D), unit)}, {_week(n.this.sql(D), unit)}), 7)"


def _timestamp_diff(n: exp.Expr) -> str | None:
    # age counts whole units, dateDiff the boundaries crossed.
    unit = c.unit(n)
    return f"age('{unit.lower()}', {n.expression.sql(D)}, {n.this.sql(D)})" if unit in c.SECONDS and unit else None


def _timestamp_trunc(n: exp.Expr) -> str | None:
    unit = c.unit(n)
    if unit not in {"MONTH", "QUARTER", "YEAR"} or n.args.get("zone"):
        return None
    return f"toDateTime64({_first_day(n.this.sql(D), unit)}, 6, 'UTC')"


def _split(n: exp.Expr) -> str:
    # An array can't be Nullable: NULL is put back around it.
    return f"splitByString({n.expression.sql(D)}, assumeNotNull({n.this.sql(D)}))"


def _bracket(n: exp.Expr) -> str | None:
    if found := c.last_item(n):
        text = found[0].sql(D)
        return f"if(isNull({text}), NULL, arrayElement(splitByString({found[1].sql(D)}, assumeNotNull({text})), -1))"
    if quantile := c.quantile(n):
        # The same rank as BigQuery. `quantileExactLow(0.25)` takes the second of 4 values, not the first.
        return f"quantileExactWeighted({quantile[1]})({quantile[0].sql(D)}, 1)"
    if item := c.split_item(n):
        return f"if(isNull({item[0].sql(D)}), NULL, arrayElementOrNull({_split(n.this)}, {item[2] + 1}))"
    if first := c.first_not_null(n):
        value, function = first.value.sql(D), "argMax" if first.descending else "argMin"
        return f"{function}IfOrNull({value}, {first.key.sql(D)}, isNotNull({value}))"
    return None


def _array_length(n: exp.Expr) -> str | None:
    if not isinstance(n.this, exp.Split):
        return None
    return f"if(isNull({n.this.this.sql(D)}), NULL, length({_split(n.this)}))"


def _string_agg(n: exp.Expr) -> str | None:
    if found := c.distinct_texts(n, D):
        return f"if(count({found[0]}) = 0, NULL, arrayStringConcat(arraySort(groupUniqArray({found[0]})), {found[1]}))"
    parts = c.text_list(n, D)
    if parts is None:
        return None
    value = parts.value.sql(D)
    texts = f"groupArray({value})"  # leaves NULLs out
    if parts.key is not None:
        pairs = f"groupArrayIf(({parts.key.sql(D)}, assumeNotNull({value})), isNotNull({value}))"
        texts = f"arrayMap(x -> x.2, {'arrayReverseSort' if parts.descending else 'arraySort'}(x -> x.1, {pairs}))"
    return f"if(count({value}) = 0, NULL, arrayStringConcat({texts}, {parts.separator}))"


def _json(n: exp.Expr) -> str | None:
    keys = c.json_keys(n)
    if keys is None:
        return None
    text, path = f"assumeNotNull({n.this.sql(D)})", ", ".join(f"'{k}'" for k in keys)
    kinds = "('String', 'Int64', 'UInt64', 'Double', 'Bool')"
    return f"if(toString(JSONType({text}, {path})) IN {kinds}, JSON_VALUE({text}, '$.{'.'.join(keys)}'), NULL)"


def _json_array(n: exp.Expr) -> str | None:
    keys = c.json_keys(n)
    if keys is None:
        return None
    path = ", ".join(f"'{k}'" for k in keys)
    items = f"JSONExtractArrayRaw(ifNull({n.this.sql(D)}, ''), {path})"
    nested = f"arrayExists(x -> startsWith(x, '{{') OR startsWith(x, '['), {items})"  # BigQuery then gives nothing
    value = "multiIf(x = 'null', NULL, startsWith(x, '\"'), JSONExtractString(x), x)"
    return f"if({nested}, [], arrayMap(x -> {value}, {items}))"


def _regexp_extract(n: exp.Expr) -> str | None:
    if n.args.get("position") or n.args.get("occurrence"):
        return None
    text, pattern = n.this.sql(D), n.expression.sql(D)
    return f"if(match({text}, {pattern}), extract({text}, {pattern}), NULL)"


def _parse(function: str) -> c.Rule:
    def _rule(n: exp.Expr) -> str | None:
        layout = n.args.get("format")
        if not isinstance(layout, exp.Literal):
            return None
        text = layout.this
        for ours, theirs in _FORMAT.items():
            text = text.replace(ours, theirs.replace("%", "\0"))
        if "%" in text:
            return None  # a directive that wasn't checked
        # parseDateTime refuses a year before 1970.
        parsed = f"parseDateTime64({n.this.sql(D)}, '{text}', 'UTC')".replace("\0", "%")
        return f"{function}({parsed})" if function else parsed

    return _rule


def _safe_cast(n: exp.Expr) -> str | None:
    kind = n.args["to"].this.name
    if kind == "DECIMAL" and not n.args["to"].expressions:
        return f"toDecimal128OrNull(trim(toString({n.this.sql(D)})), 6)"
    if kind in ("DATETIME", "TIMESTAMP", "TIMESTAMPTZ"):  # an empty text gives 1970-01-01 otherwise
        return f"toDateTime64OrNull(nullIf(toString({n.this.sql(D)}), ''), 6, 'UTC')"
    function = {"BIGINT": "toInt64OrNull", "DOUBLE": "toFloat64OrNull"}.get(kind)
    return f"{function}(trim(toString({n.this.sql(D)})))" if function else None


def _substring(n: exp.Expr) -> str | None:
    start, length = n.args.get("start"), n.args.get("length")
    if isinstance(start, exp.Literal) and start.this == "0":
        start = exp.Literal.number(1)  # BigQuery starts at the first character
    if isinstance(start, exp.Neg):
        return None if length else f"rightUTF8({n.this.sql(D)}, {start.this.sql(D)})"
    parts = [n.this.sql(D), start.sql(D) if start else "1", *([length.sql(D)] if length else [])]
    return f"substringUTF8({', '.join(parts)})"


def _pad(n: exp.Expr) -> str | None:
    fill = n.args.get("fill_pattern")
    name = "leftPadUTF8" if n.args.get("is_left") else "rightPadUTF8"
    return f"{name}({n.this.sql(D)}, {n.expression.sql(D)}, {fill.sql(D) if fill else repr(' ')})"


def _week_of_the_year(day: exp.Expr) -> str:
    """From Sunday, and 0 before the first one."""
    return "intDiv(toDayOfYear({0}) + 6 - toDayOfWeek({0}) % 7, 7)".format(day.sql(D))


def _extract(n: exp.Expr) -> str | None:
    if n.name.upper() == "DATE":
        return f"toDate32({n.expression.sql(D)})"
    if n.name.upper() == "WEEK":
        return _week_of_the_year(n.expression)
    function = {"DAYOFYEAR": "toDayOfYear", "ISOWEEK": "toISOWeek", "ISOYEAR": "toISOYear"}.get(n.name.upper())
    return f"{function}({n.expression.sql(D)})" if function else None


def _round(n: exp.Expr) -> str | None:
    # A Float64 is rounded to the even number, 2.5 to 2.
    # Behind the NULL of `n / nullIf(m, 0)` there is an infinity, which toDecimal128 refuses.
    value, decimals = n.this.sql(D), n.args.get("decimals")
    return f"round(if(isNull({value}), NULL, toDecimal128(ifNull({value}, 0), 9)), {decimals.sql(D) if decimals else 0})"


def _datetime_trunc(n: exp.Expr) -> str | None:
    unit = c.unit(n)
    if unit not in {*c.SECONDS, *c.DATE_UNITS} - {"WEEK"}:
        return None
    if first := _first_day(n.this.sql(D), unit):
        return f"toDateTime64({first}, 6, 'UTC')"
    return f"toDateTime64(dateTrunc('{unit}', {n.this.sql(D)}), 6, 'UTC')"  # a Date otherwise


def _datetime_add(n: exp.Expr) -> str | None:
    unit = c.unit(n)
    known = unit in {*c.SECONDS, *c.DATE_UNITS}
    return f"({n.this.sql(D)} + toInterval{unit.capitalize()}({c.amount(n, D)}))" if unit and known else None


def _datetime_diff(n: exp.Expr) -> str | None:
    unit = c.unit(n)
    known = unit in {*c.SECONDS, "MONTH", "QUARTER", "YEAR"}
    return f"dateDiff('{unit.lower()}', {n.expression.sql(D)}, {n.this.sql(D)})" if unit and known else None


def _array_agg(n: exp.Expr) -> str | None:
    values = c.all_not_null(n)
    if values is None:
        return None
    value = values.value.sql(D)
    pairs = f"groupArrayIf(({values.key.sql(D)}, assumeNotNull({value})), isNotNull({value}))"
    return f"arrayMap(x -> x.2, {'arrayReverseSort' if values.descending else 'arraySort'}(x -> x.1, {pairs}))"


def _ordered_array(n: exp.Expr) -> str | None:
    """`array_agg(a order by b)`: no ORDER BY there. In a pair, a NULL isn't skipped."""
    order = n.this
    if not isinstance(order, exp.Order) or len(order.expressions) != 1 or order.this.find(exp.Distinct):
        return None
    (by,) = order.expressions
    descending = bool(by.args.get("desc"))
    if bool(by.args.get("nulls_first")) == descending:
        return None  # NULL is the smallest on BigQuery, unless it is written
    key = by.this.sql(D)
    pairs = f"groupArray(((isNotNull({key}), {key}), {order.this.sql(D)}))"
    return f"arrayMap(x -> x.2, {'arrayReverseSort' if descending else 'arraySort'}(x -> x.1, {pairs}))"


def _initcap(n: exp.Expr) -> str | None:
    if not c.default_initcap(n):
        return None
    text, pattern = n.this.sql(D), f"{c.WORD}+|{c.NOT_WORD}+".replace("\\", "\\\\")
    words = f"extractAll(lowerUTF8(assumeNotNull({text})), '{pattern}')"
    capitals = f"arrayMap(w -> concat(upperUTF8(leftUTF8(w, 1)), substringUTF8(w, 2)), {words})"
    return f"if(isNull({text}), NULL, arrayStringConcat({capitals}))"


#: Its conditions are 0 or 1: fine in a WHERE, not as the value of a column.
_CONDITIONS = (
    exp.And, exp.Between, exp.EQ, exp.GT, exp.GTE, exp.In, exp.Is, exp.LT, exp.LTE, exp.Like, exp.NEQ, exp.Not, exp.Or,
)  # fmt: skip

def _bytes(function: str) -> c.Rule:
    return lambda n: f"{function}({text.sql(D)})" if (text := c.encoded(n)) is not None else None


def _of_a_timestamp(time: exp.Expr | None) -> str | None:
    """`t` in `CAST(t AS TIME)`. There is no TIME to create there: the clock is read in the timestamp."""
    if isinstance(time, exp.Cast) and time.args["to"].this == exp.DataType.Type.TIME and isinstance(time.this, exp.Column):
        return time.this.sql(D)
    return None


def _time_format(n: exp.Expr) -> str | None:
    if day := c.date_of_its_week(n):
        return f"leftPad(toString({_week_of_the_year(day)}), 2, '0')"
    value, pattern = _of_a_timestamp(c.formatted_time(n)), c.clock(n, _FORMAT)
    return f"formatDateTime({value}, {pattern})" if value and pattern else None


def _time_diff(n: exp.Expr) -> str | None:
    """The boundaries crossed, whatever the days are."""
    values = [_of_a_timestamp(v) for v in (n.this, n.expression)]
    parts = {"HOUR": ("toHour",), "MINUTE": ("toHour", "toMinute")}.get(c.unit(n) or "")
    if parts is None or None in values:
        return None
    end, start = (" * 60 + ".join(f"{part}({value})" for part in parts) for value in values)
    return f"(({end}) - ({start}))"


def _days(n: exp.Expr) -> str | None:
    found = c.days(n)
    if found is None:
        return None
    start, end = (f"toDate32({value.sql(D)})" for value in (found.start, found.end))
    count = f"toUInt32(greatest(intDiv(ifNull(dateDiff('day', {start}, {end}), -{found.step}), {found.step}) + 1, 0))"
    return f"arrayMap(i -> addDays(assumeNotNull({start}), i * {found.step}), range({count}))"


def _neighbour(function: str) -> c.Rule:
    """Without a row there, a column that isn't Nullable gives 0 or an empty text."""

    def _rule(n: exp.Expr) -> str:
        rest = [n.args[name].sql(D) for name in ("offset", "default") if n.args.get(name) is not None]
        return f"{function}({', '.join([f'toNullable({n.this.sql(D)})', *rest])})"

    return _rule


RULES: c.Rules = {
    exp.Date: _date,
    exp.LastDay: _last_day,
    exp.Format: lambda n: c.printed(n, D, "Nullable(String)"),
    exp.GenerateDateArray: _days,
    exp.Lag: _neighbour("lag"),
    exp.Lead: _neighbour("lead"),
    exp.Timestamp: lambda n: wider_dates(text) if (text := c.as_timestamp(n, D)) else None,
    exp.ArrayAgg: _ordered_array,
    exp.ArrayToString: lambda n: c.replaced(n, D),
    exp.Cast: lambda n: (
        f"CAST({n.this.sql(D)} AS Nullable(Decimal(76, 38)))"
        if n.args["to"].this == exp.DataType.Type.BIGDECIMAL and not n.args["to"].expressions
        # `Decimal` alone has no decimals.
        else f"CAST({n.this.sql(D)} AS Nullable(Decimal(28, 6)))"
        if n.args["to"].this == exp.DataType.Type.DECIMAL and not n.args["to"].expressions
        else None
    ),
    exp.LowerHex: lambda n: f"lower({text})" if (text := _bytes("hex")(n)) else None,
    exp.TimeDiff: _time_diff,
    exp.TimeToStr: _time_format,
    exp.ToBase64: _bytes("base64Encode"),
    **{condition: lambda n: f"toBool({n.sql(D)})" for condition in _CONDITIONS},
    exp.ArraySize: _array_length,
    exp.Bracket: _bracket,
    exp.Contains: lambda n: (
        f"toBool(positionUTF8(lowerUTF8({n.this.this.sql(D)}), lowerUTF8({n.expression.this.sql(D)})) > 0)"
        if isinstance(n.this, exp.Lower) and isinstance(n.expression, exp.Lower)
        else None
    ),
    exp.DateDiff: _date_diff,
    exp.DateTrunc: _date_trunc,
    exp.Datetime: lambda n: (
        f"toDateTime64(toString(toTimeZone({n.this.sql(D)}, {n.expression.sql(D)})), 6, 'UTC')"
        if isinstance(n.expression, exp.Literal)
        else None
    ),
    exp.DatetimeAdd: _datetime_add,
    exp.DatetimeDiff: _datetime_diff,
    exp.DatetimeSub: _datetime_add,
    exp.DatetimeTrunc: _datetime_trunc,
    exp.EndsWith: _test("endsWith"),
    exp.Extract: _extract,
    exp.FirstValue: _call("first_value_respect_nulls"),  # NULL is skipped otherwise
    exp.LastValue: _call("last_value_respect_nulls"),
    exp.Greatest: lambda n: c.null_if_any(n, D),
    exp.Least: lambda n: c.null_if_any(n, D),
    exp.GroupConcat: _string_agg,
    exp.Initcap: _initcap,
    exp.IgnoreNulls: _array_agg,
    exp.JSONExtractScalar: _json,
    exp.JSONValueArray: _json_array,
    exp.Left: _call2("leftUTF8"),
    exp.Length: _call("lengthUTF8"),
    exp.LogicalAnd: lambda n: f"toBool(minOrNull({n.this.sql(D)}))",
    exp.LogicalOr: lambda n: f"toBool(maxOrNull({n.this.sql(D)}))",
    exp.Lower: _call("lowerUTF8"),
    exp.Pad: _pad,
    exp.RegexpExtract: _regexp_extract,
    exp.RegexpLike: _test("match"),
    exp.Reverse: _call("reverseUTF8"),
    exp.Right: _call2("rightUTF8"),
    # A Float64 is rounded half to even, a Decimal half away from zero like BigQuery.
    exp.Round: _round,
    # An array can't be NULL there, and BigQuery stores a NULL array as an empty one.
    exp.Split: lambda n: f"if(isNull({n.this.sql(D)}), [], {_split(n)})" if isinstance(n.expression, exp.Literal) else None,
    exp.StartsWith: _test("startsWith"),
    exp.StrPosition: lambda n: (
        None
        if n.args.get("position") or n.args.get("occurrence")
        else f"positionUTF8({n.this.sql(D)}, {n.args['substr'].sql(D)})"
    ),
    exp.StrToDate: _parse("toDate32"),
    exp.StrToTime: _parse(""),
    exp.Substring: _substring,
    exp.TimestampDiff: _timestamp_diff,
    exp.TimestampTrunc: _timestamp_trunc,
    exp.TryCast: _safe_cast,
    exp.UnixMillis: lambda n: f"toUnixTimestamp64Milli(toDateTime64({n.this.sql(D)}, 3, 'UTC'))",
    # toUnixTimestamp refuses a time before 1970.
    exp.UnixSeconds: lambda n: f"toInt64(floor(toUnixTimestamp64Milli(toDateTime64({n.this.sql(D)}, 3, 'UTC')) / 1000))",
    exp.Upper: _call("upperUTF8"),
}
