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
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache

import sqlglot
from sqlglot import ErrorLevel, exp
from sqlglot.dialects.dialect import Dialect
from sqlglot.errors import SqlglotError
from sqlglot.tokens import Token, TokenType

from dbt_portable.constants import MACRO_REFERENCE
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
_BIGQUERY_ONLY_PREFIXES = ("AEAD.", "HLL_COUNT.", "KEYS.", "ML.", "NET.")

# Dialects accepting the `expr::type` shorthand.
_DOUBLE_COLON_DIALECTS = {"clickhouse", "databricks", "duckdb", "postgres", "redshift", "snowflake"}

# Keywords that can precede `(` without being a function call.
_NOT_FUNCTIONS = {"ALL", "ANY", "EXISTS", "FILTER", "GROUP", "PRIMARY", "ROW", "SOME", "TABLE", "WINDOW"}
_SUBSCRIPTS = {"OFFSET", "ORDINAL", "SAFE_OFFSET", "SAFE_ORDINAL"}
_CLOSING = {TokenType.L_PAREN: TokenType.R_PAREN, TokenType.L_BRACKET: TokenType.R_BRACKET}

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
        node = parse(fragment, self.source)
        if (self.source, self.target) == ("bigquery", "duckdb") and isinstance(node, exp.Length):
            return None  # the same; sqlglot only adds a branch for BYTES
        kind = "expr::type" if name == "::" else f"{name.upper()}(...)"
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
        elif translated is not None and not node.find(exp.Anonymous) and self._reads_the_same(fragment, name, translated):
            return None
        return Problem(kind, node, translated)

    def _only_in_source(self, name: str, node: exp.Expr) -> bool:
        if self.source != "bigquery":
            return False
        name = name.upper()
        if name in _BIGQUERY_ONLY or name.startswith(_BIGQUERY_ONLY_PREFIXES):
            return True
        if isinstance(node, exp.Date) and node.args.get("zone"):
            return True  # `date(t, 'Europe/Paris')`
        return isinstance(node, exp.GenerateDateArray) and self.target == "snowflake"

    def _reads_the_same(self, fragment: str, name: str, translated: str) -> bool:
        if name == "::" and self.target not in _DOUBLE_COLON_DIALECTS:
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


def expression_spans(tokens: list[Token], text: str, source: str) -> Iterator[tuple[int, int, str]]:
    """(start, end, function name) of every call and `::` cast."""
    function_tokens = Dialect.get_or_raise(source).parser_class.FUNC_TOKENS
    closing = _matching_tokens(tokens)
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
        if last + 1 in closing and tokens[last + 1].token_type is TokenType.L_BRACKET:
            last = closing[last + 1]
        yield tokens[first].start, tokens[last].end + 1, text[tokens[first].start : token.end + 1]


def _quotes(quotes: list) -> set[str]:
    return {q if isinstance(q, str) else q[0] for q in quotes if len(q if isinstance(q, str) else q[0]) == 1}


def _matching_tokens(tokens: list[Token]) -> dict[int, int]:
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
    return None if isinstance(node, exp.Command) else node


def generate(node: exp.Expr, dialect: str) -> str | None:
    """`node` in `dialect`, or None if sqlglot says it can't express it there."""
    logger = logging.getLogger("sqlglot")
    level = logger.level
    logger.setLevel(logging.ERROR)
    if dialect == "duckdb" and node.find(exp.CountIf):
        # COUNT_IF returns a HUGEINT there, which a BIGINT contract refuses.
        node = node.copy().transform(_count_case)
    try:
        return node.sql(dialect, unsupported_level=ErrorLevel.RAISE)
    except SqlglotError:
        return None
    finally:
        logger.setLevel(level)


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
