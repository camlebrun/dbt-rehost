"""Reads the parts of a BigQuery function that every dialect needs."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import NamedTuple

from sqlglot import exp

from dbt_portable.sql_detector import parse

Rule = Callable[[exp.Expr], "str | None"]
Rules = dict[type[exp.Expr], Rule]

DATE_UNITS = {"DAY", "WEEK", "MONTH", "QUARTER", "YEAR"}
SECONDS = {"SECOND": 1, "MINUTE": 60, "HOUR": 3_600, "DAY": 86_400}


class Days(NamedTuple):
    start: exp.Expr
    end: exp.Expr
    step: int


def days(node: exp.Expr) -> Days | None:
    """`GENERATE_DATE_ARRAY(start, end)`, by a number of days or weeks. Not by month: after January 31 and February 29,
    the engines don't agree on March."""
    if not isinstance(node, exp.GenerateDateArray):
        return None
    step = node.args.get("step")
    size = {"DAY": 1, "WEEK": 7}.get((step.text("unit") if isinstance(step, exp.Interval) else "").upper())
    count = step.this if isinstance(step, exp.Interval) else None
    if size is None or not isinstance(count, exp.Literal) or not count.name.isdigit() or count.name == "0":
        return None
    return Days(node.args["start"], node.args["end"], size * int(count.name))


def first_of_all(node: exp.Expr, dialect: str) -> tuple[str, str] | None:
    """`ARRAY_AGG(x ORDER BY a DESC, b LIMIT 1)[OFFSET(0)]`, NULLs included -> (x, what follows ORDER BY)"""
    if not isinstance(node.this, exp.ArrayAgg) or node.args.get("offset") != 0:
        return None
    order = node.this.this
    if [e.name for e in node.expressions] != ["0"] or not isinstance(order, exp.Limit) or order.expression.name != "1":
        return None
    order = order.this
    if not isinstance(order, exp.Order) or isinstance(order.this, (exp.Distinct, exp.IgnoreNulls)):
        return None
    terms = []
    for key in order.expressions:
        first = key.args.get("nulls_first")
        terms.append(f"{key.this.sql(dialect)}{' DESC' if key.args.get('desc') else ''} NULLS {'FIRST' if first else 'LAST'}")
    return order.this.sql(dialect), ", ".join(terms)


def last_item(node: exp.Expr) -> tuple[exp.Expr, exp.Expr] | None:
    """`ARRAY_REVERSE(SPLIT(text, sep))[OFFSET(0)]` -> (text, sep)"""
    split = node.this.this if isinstance(node.this, exp.ArrayReverse) else None
    if not isinstance(split, exp.Split) or node.args.get("offset") != 0 or [e.name for e in node.expressions] != ["0"]:
        return None
    return (split.this, split.expression) if isinstance(split.expression, exp.Literal) and split.expression.name else None


def printed(node: exp.Expr, dialect: str, text: str) -> str | None:
    """`FORMAT('%d-%s', a, b)`, whose arguments are an integer and a text: pieces put together. NULL if one of them is."""
    template, *values = [node.this, *node.expressions]
    if not isinstance(template, exp.Literal) or not re.fullmatch(r"(?:[^%\\]|%[ds])*", template.name):
        return None
    pieces = re.findall(r"%[ds]|[^%]+", template.name)
    if sum(piece[0] == "%" for piece in pieces) != len(values) or len(pieces) < 2:
        return None
    left = iter(values)
    written = []
    for piece in pieces:
        value = f"CAST({next(left).sql(dialect)} AS {text})" if piece[0] == "%" else None
        written.append(value or exp.Literal.string(piece).sql(dialect))
    return f"({' || '.join(written)})"  # CONCAT leaves a NULL out on Postgres and DuckDB


def distinct_texts(node: exp.Expr, dialect: str) -> tuple[str, str] | None:
    """`STRING_AGG(DISTINCT x, sep ORDER BY x)` -> (x, sep), in ascending order."""
    order, separator = node.this, node.args.get("separator")
    if not isinstance(order, exp.Order) or not isinstance(order.this, exp.Distinct) or len(order.this.expressions) != 1:
        return None
    value = order.this.expressions[0]
    if len(order.expressions) != 1 or order.expressions[0].this != value or order.expressions[0].args.get("desc"):
        return None
    return value.sql(dialect), separator.sql(dialect) if separator is not None else "','"


def as_timestamp(node: exp.Expr, dialect: str) -> str | None:
    """`TIMESTAMP(x)`, without a zone: a type without time zone, holding UTC, as everywhere here."""
    if node.args.get("zone") or node.expression:
        return None
    return exp.cast(node.this.copy(), exp.DataType.Type.TIMESTAMP).sql(dialect)


def unit(node: exp.Expr) -> str | None:
    """`DAY`, `MONTH`..., or `MONDAY`/`SUNDAY` for a week starting that day."""
    value = node.args.get("unit")
    if isinstance(value, exp.WeekStart):
        name = value.name.upper()
        return name if name in ("MONDAY", "SUNDAY") else None
    if not isinstance(value, (exp.Var, exp.Literal)):
        return None
    name = value.name.upper()
    return "MONDAY" if name == "ISOWEEK" else name


def amount(node: exp.Expr, dialect: str) -> str:
    """The number of units to add, negative for a subtraction."""
    value = node.expression
    subtract = isinstance(node, (exp.DateSub, exp.TimestampSub, exp.DatetimeSub))
    if isinstance(value, exp.Literal):
        return f"-{value.this}" if subtract else str(value.this)
    return f"{'-' if subtract else ''}({value.sql(dialect)})"


def null_if_any(node: exp.Expr, dialect: str) -> str:
    """`GREATEST` and `LEAST` where the engine ignores NULL: BigQuery gives NULL as soon as one is."""
    values = [node.this, *node.expressions]
    tests = " OR ".join(f"{(exp.paren(v) if isinstance(v, exp.Binary) else v).sql(dialect)} IS NULL" for v in values)
    return f"CASE WHEN {tests} THEN NULL ELSE {node.sql(dialect)} END"


def from_the_first(node: exp.Expr, dialect: str) -> str | None:
    """`substr(s, 0, 2)`: BigQuery starts at the first character, the others one before it."""
    start = node.args.get("start")
    if not isinstance(start, exp.Literal) or start.this != "0":
        return None
    first = node.copy()
    first.set("start", exp.Literal.number(1))
    return first.sql(dialect)


def date_of_its_week(node: exp.Expr) -> exp.Expr | None:
    """The date in `format_date('%U', d)`, the week from Sunday. None for any other format."""
    text = node.args.get("format")
    if not isinstance(text, exp.Literal) or text.this != "%U":
        return None
    return node.this.this if isinstance(node.this, exp.TsOrDsToDate) else node.this


def json_keys(node: exp.Expr) -> list[str] | None:
    """`$.a.b` -> ['a', 'b']. None for anything but plain keys."""
    path = node.expression
    if not isinstance(path, exp.JSONPath):
        return None
    keys = [p for p in path.expressions if not isinstance(p, exp.JSONPathRoot)]
    if not keys or not all(isinstance(k, exp.JSONPathKey) and str(k.this).isidentifier() for k in keys):
        return None
    return [str(k.this) for k in keys]


def quantile(node: exp.Expr) -> tuple[exp.Expr, float] | None:
    """`APPROX_QUANTILES(x, n)[OFFSET(k)]` -> (x, k/n)"""
    values = node.this
    if not isinstance(values, exp.ApproxQuantiles) or node.args.get("offset") != 0 or len(node.expressions) != 1:
        return None
    n, k = values.expression, node.expressions[0]
    if not (isinstance(n, exp.Literal) and isinstance(k, exp.Literal)) or isinstance(values.this, exp.Distinct):
        return None
    return values.this, int(k.this) / int(n.this)


def split_item(node: exp.Expr) -> tuple[exp.Expr, exp.Expr, int] | None:
    """`SPLIT(text, sep)[OFFSET(k)]` -> (text, sep, k)"""
    split = node.this
    if not isinstance(split, exp.Split) or node.args.get("offset") != 0 or len(node.expressions) != 1:
        return None
    k = node.expressions[0]
    if not isinstance(k, exp.Literal) or not isinstance(split.expression, exp.Literal):
        return None
    return split.this, split.expression, int(k.this)


class First(NamedTuple):
    value: exp.Expr
    key: exp.Expr
    descending: bool


def first_not_null(node: exp.Expr) -> First | None:
    """`ARRAY_AGG(x IGNORE NULLS ORDER BY k LIMIT 1)[OFFSET(0)]`, with one sort key."""
    inner = node.this
    if not isinstance(inner, exp.IgnoreNulls) or not isinstance(inner.this, exp.ArrayAgg):
        return None
    if node.args.get("offset") != 0 or [e.name for e in node.expressions] != ["0"]:
        return None
    order = inner.this.this
    if isinstance(order, exp.Limit):
        order = order.this
    if not isinstance(order, exp.Order) or len(order.expressions) != 1 or isinstance(order.this, exp.Distinct):
        return None
    key = order.expressions[0]
    return First(order.this, key.this, bool(key.args.get("desc")))


def all_not_null(node: exp.Expr) -> First | None:
    """`ARRAY_AGG(x IGNORE NULLS ORDER BY k)`, with one sort key and no LIMIT."""
    order = node.this.this if isinstance(node.this, exp.ArrayAgg) else None
    if not isinstance(order, exp.Order) or len(order.expressions) != 1 or isinstance(order.this, exp.Distinct):
        return None
    key = order.expressions[0]
    return First(order.this, key.this, bool(key.args.get("desc")))


def filtered_array(node: exp.Expr, dialect: str) -> str | None:
    values = all_not_null(node)
    if values is None:
        return None
    value = values.value.sql(dialect)
    order = f"{values.key.sql(dialect)} {'DESC NULLS LAST' if values.descending else 'NULLS FIRST'}"
    return f"ARRAY_AGG({value} ORDER BY {order}) FILTER (WHERE {value} IS NOT NULL)"


def milliseconds(node: exp.Expr) -> bool:
    """`TIMESTAMP_MILLIS(x)`"""
    return isinstance(node.args.get("scale"), exp.Literal) and node.args["scale"].name == "3"


def to_timestamp_node(node: exp.Expr) -> exp.Expr:
    """`PARSE_DATETIME` as `PARSE_TIMESTAMP`: both become a type without time zone."""
    return exp.StrToTime(this=node.this, format=node.args.get("format"))


class TextList(NamedTuple):
    value: exp.Expr
    separator: str
    key: exp.Expr | None
    descending: bool


def text_list(node: exp.Expr, dialect: str) -> TextList | None:
    """`STRING_AGG(x, sep ORDER BY k)` with at most one sort key, no DISTINCT nor LIMIT."""
    if node.find(exp.Limit, exp.Distinct):
        return None
    separator = node.args.get("separator")
    text = separator.sql(dialect) if separator is not None else "','"  # BigQuery's default
    if not isinstance(node.this, exp.Order):
        return TextList(node.this, text, None, False)
    if len(node.this.expressions) != 1:
        return None
    key = node.this.expressions[0]
    return TextList(node.this.this, text, key.this, bool(key.args.get("desc")))


def with_default_separator(node: exp.Expr) -> exp.Expr:
    if node.args.get("separator") is not None:
        return node
    node = node.copy()
    node.set("separator", exp.Literal.string(","))
    return node


def default_initcap(node: exp.Expr) -> bool:
    """`INITCAP(x)` without its own list of delimiters."""
    default = parse("initcap(x)", "bigquery")
    return default is not None and node.expression == default.expression


#: What INITCAP takes for a word on BigQuery: an apostrophe doesn't end it. For a SQL literal.
WORD = r"[\p{L}\p{N}'']"
NOT_WORD = r"[^\p{L}\p{N}'']"


CLOCK_UNITS = {"HOUR", "MINUTE", "SECOND"}
_CLOCK_FORMAT = re.compile(r"(?:%[HMS]|[:. -])+")
_PLAIN = re.compile(r"[A-Za-z0-9 ]+")


def encoded(node: exp.Expr) -> exp.Expr | None:
    """The text inside `TO_HEX(CAST(text AS BYTES))`."""
    cast = node.this
    return cast.this if isinstance(cast, exp.Cast) and cast.args["to"].this == exp.DataType.Type.BINARY else None


def replaced(node: exp.Expr, dialect: str) -> str | None:
    """`ARRAY_TO_STRING(SPLIT(text, ','), '|')`, with two separators that are written there: no array is needed."""
    split, joined = node.this, node.expression
    if not isinstance(split, exp.Split) or node.args.get("null"):
        return None
    if not all(isinstance(v, exp.Literal) and v.is_string for v in (split.expression, joined)) or not split.expression.name:
        return None
    return f"REPLACE({split.this.sql(dialect)}, {split.expression.sql(dialect)}, {joined.sql(dialect)})"


def clock(node: exp.Expr, written: dict[str, str]) -> str | None:
    """The format of a TIME as a SQL text, when it only holds hours, minutes, seconds and separators."""
    text = node.args.get("format")
    if not isinstance(text, exp.Literal) or not _CLOCK_FORMAT.fullmatch(text.name):
        return None
    return "'" + re.sub("%[HMS]", lambda m: written[m.group(0)], text.name) + "'"


def formatted_time(node: exp.Expr) -> exp.Expr | None:
    """The TIME inside `FORMAT_TIME(format, time)`. None for a date or a timestamp."""
    return node.this.this if isinstance(node.this, exp.TsOrDsToTime) else None


def leading(node: exp.Expr) -> tuple[exp.Expr, str] | None:
    """`LTRIM(text, 'H')` -> (text, 'H'), for characters that mean nothing in a pattern."""
    removed = node.args.get("expression")
    if node.args.get("position") != "LEADING" or not isinstance(removed, exp.Literal) or not _PLAIN.fullmatch(removed.name):
        return None
    return node.this, removed.name


def hashed(node: exp.Expr) -> exp.Expr | None:
    """The text inside `TO_HEX(SHA256(text))`."""
    digest = node.this
    if isinstance(digest, exp.SHA2Digest) and digest.args.get("length") and digest.args["length"].name == "256":
        return digest.this
    return None
