"""Decides whether one SQL expression carries over from one dialect to another, for
any pair of dialects sqlglot knows. How to rewrite it is sql_rewriter.py's job.

Each function call or cast is checked on its own rather than as part of a whole
parsed statement, because Jinja control flow (`{% if %}`, `{% for %}`) means a dbt
model is often not one valid SQL statement until it is rendered.

An expression is portable when the target dialect reads the source text the same
way the source dialect does, AND every function/type name in it survives. Both are
needed: sqlglot's parsers are lenient, e.g. its DuckDB parser accepts `SAFE_CAST`,
which DuckDB itself rejects. This errs on the side of reporting.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from functools import lru_cache

import sqlglot
from sqlglot import ErrorLevel, exp
from sqlglot.dialects.dialect import Dialect
from sqlglot.errors import SqlglotError
from sqlglot.tokens import Token, TokenType

from dbt_portable.constants import KEPT, MACRO_REFERENCE
from dbt_portable.jinja_mask import PLACEHOLDER_PREFIX

# sqlglot node -> dbt cross-database macro covering it. Keyed by AST node, so it
# holds for every source dialect whatever the function is called there.
MACRO_BY_NODE: dict[type[exp.Expr], str] = {
    exp.AnyValue: "any_value",
    exp.ArrayConcat: "array_concat",
    exp.Cast: "cast",
    exp.Concat: "concat",
    exp.CurrentTimestamp: "current_timestamp",
    exp.DateAdd: "dateadd",
    exp.DateDiff: "datediff",
    exp.DateSub: "dateadd",
    exp.DateTrunc: "date_trunc",
    exp.DatetimeAdd: "dateadd",
    exp.DatetimeDiff: "datediff",
    exp.DatetimeSub: "dateadd",
    exp.GroupConcat: "listagg",
    exp.LastDay: "last_day",
    exp.Length: "length",
    exp.LogicalOr: "bool_or",
    exp.MD5: "hash",
    exp.Right: "right",
    exp.SplitPart: "split_part",
    exp.StrPosition: "position",
    exp.TimestampAdd: "dateadd",
    exp.TimestampDiff: "datediff",
    exp.TimestampSub: "dateadd",
    exp.TimestampTrunc: "date_trunc",
    exp.TryCast: "safe_cast",
}
_SIGNATURES = {signature.split("(")[0]: signature for signature in MACRO_REFERENCE}

# sqlglot output known to be wrong whatever the target, so never suggested.
_UNRELIABLE_NODES: tuple[type[exp.Expr], ...] = (exp.ApproxQuantiles,)
_UNRELIABLE_TYPES = {"BIGNUMERIC"}
# Same, when this dialect is on either side. Snowflake's REGEXP_LIKE must match the
# whole string, everyone else's matches a part of it: it compiles, and returns
# different rows.
_UNRELIABLE_NODES_BY_DIALECT: dict[str, tuple[type[exp.Expr], ...]] = {"snowflake": (exp.RegexpLike,)}

# Read the same everywhere by sqlglot, but BigQuery alone has them.
_BIGQUERY_ONLY = {"ERROR", "FARM_FINGERPRINT", "RANGE_BUCKET", "ST_GEOGPOINT"}
#: Same, but they have a translation. Snowflake's emulator accepts them, Snowflake doesn't.
_BIGQUERY_NAMES = frozenset(
    """
    datetime datetime_add datetime_diff datetime_sub datetime_trunc format_datetime format_time parse_datetime
    parse_time time_add time_diff time_sub time_trunc timestamp_micros timestamp_millis unix_micros unix_millis
    """.upper().split()
)
_BIGQUERY_ONLY_PREFIXES = ("AEAD.", "HLL_COUNT.", "KEYS.", "ML.", "NET.")

# Dialects accepting the `expr::type` shorthand.
DOUBLE_COLON_DIALECTS = {"clickhouse", "databricks", "duckdb", "postgres", "redshift", "snowflake"}

# Keywords that can precede `(` without being a function call.
_NOT_FUNCTIONS = {"ALL", "ANY", "EXISTS", "FILTER", "GROUP", "PRIMARY", "ROW", "SOME", "TABLE", "WINDOW"}
_SUBSCRIPTS = {"OFFSET", "ORDINAL", "SAFE_OFFSET", "SAFE_ORDINAL"}
_AFTER_COLUMNS = {TokenType.FROM, TokenType.R_PAREN, TokenType.UNION, TokenType.WHERE, TokenType.SEMICOLON}
_AFTER_ORDER = {"LIMIT", "OFFSET", "FETCH", "ROWS", "RANGE", "GROUPS", "UNION", ";", ")"}
_CLOSING = {TokenType.L_PAREN: TokenType.R_PAREN, TokenType.L_BRACKET: TokenType.R_BRACKET}

DIVISION, SUBTRACTION, INTERVAL, CONDITION = "/", "-", "interval", "condition"
_INTERVAL_UNITS = {"YEAR", "QUARTER", "MONTH", "WEEK", "DAY", "HOUR", "MINUTE", "SECOND"}
_KINDS = {"::": "expr::type", DIVISION: "a / b", SUBTRACTION: "a - b", INTERVAL: "a + interval"}
_KINDS[CONDITION] = "condition in a SELECT"

NO_EQUIVALENT = "no reliable automatic equivalent, rewrite by hand"


@dataclass(frozen=True)
class Problem:
    """An expression `target` doesn't read the way `source` does."""

    kind: str
    node: exp.Expr | None
    #: sqlglot's version for the target; None when there isn't one worth trusting.
    translated: str | None

    @property
    def macro(self) -> str | None:
        return MACRO_BY_NODE.get(type(self.node)) if self.node is not None else None

    def advice(self, target: str) -> str:
        """What to tell a human when it can't be rewritten."""
        if self.node is None:
            return "sqlglot could not parse this expression, check it by hand"
        if self.macro and not isinstance(self.node, exp.Cast):
            return f"dbt.{_SIGNATURES[self.macro]}"
        if isinstance(self.node, (exp.Anonymous, exp.Dot)):
            return f"function unknown to sqlglot, check that {target} has it"
        return self.translated or NO_EQUIVALENT


class SqlDetector:
    def __init__(self, source: str, target: str) -> None:
        self.source = source
        self.target = target
        source_tokenizer = Dialect.get_or_raise(source).tokenizer_class
        target_tokenizer = Dialect.get_or_raise(target).tokenizer_class
        self.foreign_identifier_quotes = _quotes(source_tokenizer.IDENTIFIERS) - _quotes(target_tokenizer.IDENTIFIERS)
        self.foreign_string_quotes = _quotes(source_tokenizer.QUOTES) - _quotes(target_tokenizer.QUOTES)

    def check(self, fragment: str, name: str) -> Problem | None:
        problem = self.problem(fragment, name)
        node, translated = problem.node, problem.translated
        if node is None or translated is None or node.find(exp.Anonymous) or self._only_in_source(name, node):
            return problem
        if self.source == "bigquery" and name.upper() in _BIGQUERY_NAMES:
            same = translated.upper().startswith(f"{name.upper()}(")
            return replace(problem, translated=None) if same else problem
        return None if self._reads_the_same(fragment, name, translated) else problem

    def problem(self, fragment: str, name: str) -> Problem:
        """What to know about `fragment` to rewrite it, whether or not it needs it."""
        node = parse(fragment, self.source)
        kind = _KINDS.get(name) or f"{name.upper()}(...)"
        if node is None:
            return Problem(kind, None, None)
        if isinstance(node, exp.Cast):
            type_name = node.to.sql(self.source).lower()
            kind = f"::{type_name}" if name == "::" else f"{name.lower()}(... as {type_name})"

        nodes = _UNRELIABLE_NODES
        for dialect in (self.source, self.target):
            nodes += _UNRELIABLE_NODES_BY_DIALECT.get(dialect, ())
        unreliable = bool(node.find(*nodes)) or bool(_UNRELIABLE_TYPES & _words(fragment, self.source))
        translated = None if unreliable else generate(node, self.target)
        if self._only_in_source(name, node):
            translated = None
        return Problem(kind, node, translated)

    def _only_in_source(self, name: str, node: exp.Expr) -> bool:
        if self.source != "bigquery":
            return False
        name = name.upper()
        if name in _BIGQUERY_ONLY or name.startswith(_BIGQUERY_ONLY_PREFIXES):
            return True
        if isinstance(node, exp.Date) and node.args.get("zone"):
            return True  # `date(t, 'Europe/Paris')`
        if isinstance(node, exp.GroupConcat) and node.find(exp.Limit):
            return True  # `string_agg(a, ',' limit 2)`
        return isinstance(node, exp.GenerateDateArray) and self.target == "snowflake"

    def _reads_the_same(self, fragment: str, name: str, translated: str) -> bool:
        if name == "::" and self.target not in DOUBLE_COLON_DIALECTS:
            return False
        if fragment.endswith("()") and "(" not in translated:
            return False  # `current_date()`: parentheses the target may reject
        as_target = parse(fragment, self.target)
        if as_target is None:
            return False
        # Case-insensitive: some dialects keep a function name as it was typed.
        if (generate(as_target, self.target) or "").upper() != translated.upper():
            return False
        return _words(fragment, self.source) <= _words(translated, self.target)


def window_spans(tokens: list[Token], calls: Iterable[tuple[int, int, str]]) -> Iterator[tuple[int, int]]:
    """`f(x) over (...)` as a whole, for each of these calls."""
    closing = matching_tokens(tokens)
    starts = {end: start for start, end, _ in calls}
    for i, token in enumerate(tokens[:-1]):
        if i == 0 or token.text.upper() != "OVER" or tokens[i - 1].end + 1 not in starts:
            continue
        yield starts[tokens[i - 1].end + 1], tokens[closing.get(i + 1, i + 1)].end + 1


def expression_spans(tokens: list[Token], text: str, source: str) -> Iterator[tuple[int, int, str]]:
    """(start, end, function name) of every call and `::` cast."""
    function_tokens = Dialect.get_or_raise(source).parser_class.FUNC_TOKENS
    closing = matching_tokens(tokens)
    stars = {star.start for star, _ in star_spans(tokens)}
    for i, token in enumerate(tokens):
        previous = tokens[i - 1].token_type if i else None
        if token.token_type is TokenType.DCOLON:
            operand = _operand_start(tokens, i - 1, closing)
            last = i + 1
            if last + 1 in closing:
                last = closing[last + 1]
            if operand is not None and last < len(tokens):
                yield tokens[operand].start, tokens[last].end + 1, "::"
            continue
        if i + 1 not in closing or tokens[i + 1].token_type is not TokenType.L_PAREN:
            continue
        name = text[token.start : token.end + 1]
        if (
            token.token_type not in function_tokens
            or name.upper() in _NOT_FUNCTIONS
            or name.startswith(PLACEHOLDER_PREFIX)
            # `date_trunc(d, week(monday))`: a date part.
            or (name.upper() == "WEEK" and tokens[i + 2].text.upper().endswith("DAY"))
            # `* replace (a as b)`
            or (name.upper() == "REPLACE" and token.start in stars)
            # `as numeric(18, 3)`, `::varchar(10)`: a type, not a call.
            or previous in (TokenType.ALIAS, TokenType.DCOLON)
            # `x[OFFSET(1)]`: part of the subscript.
            or (previous is TokenType.L_BRACKET and name.upper() in _SUBSCRIPTS)
        ):
            continue
        first = i
        while first >= 2 and tokens[first - 1].token_type is TokenType.DOT:
            first -= 2  # `net.host(x)`, `safe.parse_date(x)`
        last = closing[i + 1]
        # `f(x)[1]`, and `quantileExact(0.5)(n)`
        if last + 1 in closing and (tokens[last + 1].token_type is TokenType.L_BRACKET or source == "clickhouse"):
            last = closing[last + 1]
        yield tokens[first].start, tokens[last].end + 1, text[tokens[first].start : token.end + 1]


def division_spans(tokens: list[Token], windows: Iterable[tuple[int, int]]) -> Iterator[tuple[int, int, str]]:
    """Every `a / b`. Of `a / b / c`, only the first: what follows divides its result."""
    closing = matching_tokens(tokens)
    windows = list(windows)
    window_starts = {end: start for start, end in windows}
    window_ends = dict(windows)
    ends = {token.end + 1: i for i, token in enumerate(tokens)}
    starts = {token.start: i for i, token in enumerate(tokens)}
    for i, token in enumerate(tokens):
        if token.token_type is not TokenType.SLASH or i == 0 or i + 1 >= len(tokens):
            continue
        window = window_starts.get(tokens[i - 1].end + 1)
        first = starts[window] if window is not None else _operand_start(tokens, i - 1, closing)
        if first is None or (first and tokens[first - 1].token_type is TokenType.SLASH):
            continue
        last = i + 1
        if tokens[last].token_type is TokenType.DASH and last + 1 < len(tokens):
            last += 1
        over = window_ends.get(tokens[last].start)  # `n / sum(n) over ()`
        last = closing.get(last, last) if over is None else ends[over]
        while last + 1 < len(tokens):
            if tokens[last + 1].token_type is TokenType.DOT and last + 2 < len(tokens):
                last += 2
            elif last + 1 in closing and tokens[last].token_type is not TokenType.R_PAREN:
                last = closing[last + 1]
            else:
                break
        yield tokens[first].start, tokens[last].end + 1, DIVISION


def condition_spans(tokens: list[Token], text: str, source: str) -> Iterator[tuple[int, int, str]]:
    """The columns of a SELECT that are a condition: `a = b as same`, without the alias."""
    closing = matching_tokens(tokens)
    tests: tuple[type[exp.Expr], ...] = (exp.Predicate, exp.Connector, exp.Not)
    if source == "clickhouse":  # 0 or 1 there too
        tests += (exp.StartsWith, exp.EndsWith)
    for i, token in enumerate(tokens):
        if token.token_type is not TokenType.SELECT:
            continue
        first = j = i + 1
        while True:
            at_end = j >= len(tokens) or tokens[j].token_type in _AFTER_COLUMNS
            if at_end or tokens[j].token_type is TokenType.COMMA:
                last = j - 1
                ours = tokens[last].text == KEPT  # a `where` reads it: it has to stay a condition
                if last - 2 >= first and tokens[last - 1].token_type is TokenType.ALIAS:
                    last -= 2
                while last > first and closing.get(first) == last:  # `(a = b)`
                    first, last = first + 1, last - 1
                if last > first and not ours:
                    start, end = tokens[first].start, tokens[last].end + 1
                    if isinstance(parse(text[start:end], source), tests):
                        yield start, end, CONDITION
                if at_end:
                    break
                first = j + 1
            j = closing.get(j, j) + 1


def minus_spans(tokens: list[Token]) -> Iterator[tuple[int, int]]:
    """Every `a - b` between two columns, calls or casts."""
    closing = matching_tokens(tokens)
    names = (TokenType.VAR, TokenType.IDENTIFIER)
    for i, token in enumerate(tokens[1:-1], 1):
        after = tokens[i + 1]
        if token.token_type is not TokenType.DASH:
            continue
        closed = closing.get(i + 1, len(tokens)) + 1
        in_parentheses = closed < len(tokens) and tokens[closed].token_type is TokenType.DCOLON  # `(d)::date`
        if not (after.token_type in names or after.text.upper() == "CAST" or in_parentheses):
            continue
        before = i - 1
        if tokens[before - 1].token_type is TokenType.DCOLON:
            before -= 2
        first, last = _operand_start(tokens, before, closing), closing[i + 1] if in_parentheses else i + 1
        while last + 2 < len(tokens) and tokens[last + 1].token_type in (TokenType.DOT, TokenType.DCOLON):
            last += 2
        if first is not None:
            yield tokens[first].start, tokens[closing.get(last + 1, last)].end + 1


def interval_spans(tokens: list[Token]) -> Iterator[tuple[int, int, str]]:
    """`a + interval 1 day`, for each interval added or taken away."""
    closing = matching_tokens(tokens)
    for i, token in enumerate(tokens):
        if token.token_type is not TokenType.INTERVAL or i < 2 or i + 1 >= len(tokens):
            continue
        if tokens[i - 1].token_type not in (TokenType.PLUS, TokenType.DASH):
            continue
        before = i - 2
        if tokens[before - 1].token_type is TokenType.DCOLON:
            before -= 2
        first, last = _operand_start(tokens, before, closing), closing.get(i + 1, i + 1)
        if last + 1 < len(tokens) and tokens[last + 1].text.upper().rstrip("S") in _INTERVAL_UNITS:
            last += 1
        if first is not None:
            yield tokens[first].start, tokens[last].end + 1, INTERVAL


def order_spans(tokens: list[Token]) -> Iterator[tuple[int, int, bool]]:
    """(start, end, descending) of what a window, or a query with a LIMIT, is ordered by, when it
    doesn't say where NULLs go. Not the ORDER BY of an aggregate."""
    closing = matching_tokens(tokens)
    opening: dict[int, int] = {}
    for start, end in sorted(closing.items()):  # the innermost comes last
        opening.update(dict.fromkeys(range(start + 1, end), start))
    for i, token in enumerate(tokens):
        if token.token_type is not TokenType.ORDER_BY:
            continue
        parent = opening.get(i)
        last = closing[parent] if parent is not None else len(tokens)
        terms, first, j = [], i + 1, i + 1
        while j < last and tokens[j].text.upper() not in _AFTER_ORDER:
            if tokens[j].token_type is TokenType.COMMA:
                terms.append((first, j - 1))
                first = j + 1
            j = closing.get(j, j) + 1
        terms.append((first, min(j, last) - 1))
        in_query = parent is None or tokens[parent + 1].text.upper() in ("SELECT", "WITH")
        limited = in_query and j < last and tokens[j].text.upper() in ("LIMIT", "FETCH", "OFFSET")
        if not limited:
            if parent is None or not parent or tokens[parent - 1].text.upper() == "GROUP":
                continue  # `within group (order by a)`
            named = tokens[parent - 1].token_type is TokenType.ALIAS and parent + 1 == i
            partitioned = tokens[parent + 1].token_type is TokenType.PARTITION_BY
            if not (tokens[parent - 1].text.upper() == "OVER" or named or partitioned):
                continue
        for start, end in terms:
            if start <= end and not any(t.text.upper() == "NULLS" for t in tokens[start : end + 1]):
                yield tokens[start].start, tokens[end].end + 1, tokens[end].text.upper() == "DESC"


def shape_spans(tokens: list[Token]) -> Iterator[tuple[int, int]]:
    """What may be the SQL of a case without being a call: a column of a SELECT, what is between
    parentheses, a CASE."""
    closing = matching_tokens(tokens)
    cases: list[int] = []
    for i, token in enumerate(tokens):
        if token.token_type is TokenType.L_PAREN and i in closing and closing[i] > i + 1:
            yield tokens[i + 1].start, tokens[closing[i] - 1].end + 1
        if token.token_type is TokenType.CASE:
            cases.append(i)
        elif token.token_type is TokenType.END and cases:
            yield tokens[cases.pop()].start, token.end + 1
        if token.token_type is not TokenType.SELECT:
            continue
        first = j = i + 1
        while True:
            at_end = j >= len(tokens) or tokens[j].token_type in _AFTER_COLUMNS
            if at_end or tokens[j].token_type is TokenType.COMMA:
                last = j - 1
                if last - 2 >= first and tokens[last - 1].token_type is TokenType.ALIAS:
                    last -= 2
                if last > first:
                    yield tokens[first].start, tokens[last].end + 1
                if at_end:
                    break
                first = j + 1
            j = closing.get(j, j) + 1


def today_spans(tokens: list[Token]) -> Iterator[tuple[int, int]]:
    """`current_date`, with or without its parentheses. Not a call for the others."""
    for i, token in enumerate(tokens):
        if token.token_type is TokenType.CURRENT_DATE and not (i and tokens[i - 1].token_type is TokenType.DOT):
            empty = [t.token_type for t in tokens[i + 1 : i + 3]] == [TokenType.L_PAREN, TokenType.R_PAREN]
            if empty or i + 1 == len(tokens) or tokens[i + 1].token_type is not TokenType.L_PAREN:
                yield token.start, tokens[i + 2 if empty else i].end + 1


def star_spans(tokens: list[Token]) -> Iterator[tuple[Token, str]]:
    """The EXCEPT and REPLACE of `* except (a) replace (b as c)`."""
    closing = matching_tokens(tokens)
    for i, token in enumerate(tokens):
        j = i + 1
        while token.token_type is TokenType.STAR and j + 1 in closing and tokens[j].text.upper() in ("EXCEPT", "REPLACE"):
            yield tokens[j], tokens[j].text.upper()
            j = closing[j + 1] + 1


def _quotes(quotes: list) -> set[str]:
    return {q if isinstance(q, str) else q[0] for q in quotes if len(q if isinstance(q, str) else q[0]) == 1}


def matching_tokens(tokens: list[Token]) -> dict[int, int]:
    """Index of each opening paren/bracket -> index of the one closing it. An
    unbalanced one (split across Jinja branches) is left out."""
    closing: dict[int, int] = {}
    open_tokens: list[int] = []
    for i, token in enumerate(tokens):
        if token.token_type in _CLOSING:
            open_tokens.append(i)
        elif open_tokens and token.token_type is _CLOSING[tokens[open_tokens[-1]].token_type]:
            closing[open_tokens.pop()] = i
    return closing


def _operand_start(tokens: list[Token], last: int, closing: dict[int, int]) -> int | None:
    """First token of the operand ending at `last`: `a.b`, `f(x)`, `(x + y)`, or
    Snowflake's `json:path`."""
    if last < 0:
        return None
    opening = {close: start for start, close in closing.items()}
    first = last
    while True:
        first = opening.get(first, first)
        is_group = tokens[first].token_type in _CLOSING
        if is_group and first and tokens[first - 1].token_type in (TokenType.VAR, TokenType.IDENTIFIER):
            first -= 1
        if first >= 2 and tokens[first - 1].token_type in (TokenType.DOT, TokenType.COLON):
            first -= 2
        else:
            return first


@lru_cache(maxsize=4096)
def parse(sql: str, dialect: str) -> exp.Expr | None:
    try:
        node = sqlglot.parse_one(sql, read=dialect)
    except SqlglotError:
        return None
    # A fragment is one expression; anything else means it was misread.
    if isinstance(node, exp.Command):
        return None
    return node.transform(_is_null) if dialect == "clickhouse" else node


def generate(node: exp.Expr, dialect: str) -> str | None:
    """`node` in `dialect`, or None if sqlglot says it can't express it there."""
    logger = logging.getLogger("sqlglot")
    level = logger.level
    logger.setLevel(logging.ERROR)
    if dialect == "duckdb" and node.find(exp.CountIf):
        # COUNT_IF returns a HUGEINT there, which a BIGINT contract refuses.
        node = node.copy().transform(_count_case)
    if dialect in _LETTERS_ARE_PATTERNS and any(_has_text(n) for n in node.find_all(*_WITH_A_FORMAT)):
        node = node.copy().transform(_quote_the_text)
    try:
        written = node.sql(dialect, unsupported_level=ErrorLevel.RAISE)
        return wider_dates(written) if dialect == "clickhouse" else written
    except (SqlglotError, AttributeError, TypeError):  # sqlglot fails on `datetime(a)` for DuckDB
        return None
    finally:
        logger.setLevel(level)


#: Where a letter of a date format is a pattern: `DDTHH24` is read as the day with its suffix, `DDTH`, then `H24`.
_LETTERS_ARE_PATTERNS = frozenset({"postgres", "redshift", "snowflake"})
_WITH_A_FORMAT = (exp.StrToDate, exp.StrToTime, exp.ParseDatetime, exp.TimeToStr)
#: A directive, a text already in quotes, or letters.
_FORMAT_PARTS = re.compile(r'%[-EO]?.|"[^"]*"|[^\W\d_]+')


def format_text(pattern: str) -> list[str]:
    """The letters of a date format that aren't a directive: `T` and `Z` in `%Y-%m-%dT%H:%M:%SZ`."""
    return [part for part in _FORMAT_PARTS.findall(pattern) if part[0] != "%"]


def _has_text(node: exp.Expr) -> bool:
    pattern = node.args.get("format")
    return isinstance(pattern, exp.Literal) and bool(format_text(pattern.name))


def _quote_the_text(node: exp.Expr) -> exp.Expr:
    if isinstance(node, _WITH_A_FORMAT) and _has_text(node):
        quoted = _FORMAT_PARTS.sub(lambda m: m[0] if m[0][0] in '%"' else f'"{m[0]}"', node.args["format"].name)
        node.set("format", exp.Literal.string(quoted))
    return node


def _is_null(node: exp.Expr) -> exp.Expr:
    """`isNull(a)`, that sqlglot doesn't know."""
    name = node.name.upper() if isinstance(node, exp.Anonymous) else ""
    if name not in ("ISNULL", "ISNOTNULL") or len(node.expressions) != 1:
        return node
    null = exp.Is(this=node.expressions[0], expression=exp.Null())
    return null if name == "ISNULL" else exp.Not(this=null)


def wider_dates(sql: str) -> str:
    """`Date` and `DateTime` start in 1970 on ClickHouse: `cast('1967-03-15' as Date)` gives 1970-01-01, without an error."""
    sql = re.sub(r"\bNullable\(DATE\)", "Nullable(Date32)", sql, flags=re.IGNORECASE)
    return re.sub(r"\bNullable\(DateTime(?:64)?\)", "Nullable(DateTime64(6, 'UTC'))", sql, flags=re.IGNORECASE)


def _count_case(node: exp.Expr) -> exp.Expr:
    if not isinstance(node, exp.CountIf) or isinstance(node.this, exp.Distinct):
        return node
    return exp.Count(this=exp.Case(ifs=[exp.If(this=node.this, true=exp.Literal.number(1))]))


@lru_cache(maxsize=4096)
def _words(sql: str, dialect: str) -> frozenset[str]:
    """Every name and keyword in `sql`, string contents and numbers left out."""
    ignored = {TokenType.STRING, TokenType.RAW_STRING, TokenType.NUMBER}
    return frozenset(
        t.text.upper()
        for t in sqlglot.tokenize(sql, read=dialect)
        if t.token_type not in ignored and t.text.replace("_", "a").isalnum()
    )
