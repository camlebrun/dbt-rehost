"""Finds SQL that doesn't carry over from one dialect to another, for any pair of
dialects sqlglot knows. It only finds and describes: how to rewrite is not decided
here.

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
from collections.abc import Callable, Iterator
from functools import lru_cache

import sqlglot
from sqlglot import ErrorLevel, exp
from sqlglot.dialects.dialect import Dialect
from sqlglot.errors import SqlglotError
from sqlglot.tokens import Token, TokenType

from dbt_portable.constants import (
    CONFIDENCE_SQLGLOT,
    MACRO_REFERENCE,
    SUPPORT_MANUAL,
    SUPPORT_NO_MACRO,
)
from dbt_portable.findings import Match
from dbt_portable.jinja_mask import PLACEHOLDER_PREFIX, MaskedSql, inside_spans, target_guarded_spans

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

# Dialects accepting the `expr::type` shorthand.
_DOUBLE_COLON_DIALECTS = {"clickhouse", "databricks", "duckdb", "postgres", "redshift", "snowflake"}

# Keywords that can precede `(` without being a function call.
_NOT_FUNCTIONS = {"ALL", "ANY", "EXISTS", "FILTER", "GROUP", "PRIMARY", "ROW", "SOME", "TABLE", "WINDOW"}
_SUBSCRIPTS = {"OFFSET", "ORDINAL", "SAFE_OFFSET", "SAFE_ORDINAL"}
_CLOSING = {TokenType.L_PAREN: TokenType.R_PAREN, TokenType.L_BRACKET: TokenType.R_BRACKET}

NO_EQUIVALENT = "no reliable automatic equivalent, rewrite by hand"


class SqlDetector:
    def __init__(self, source: str, target: str, macro_confidence: Callable[[str], str]) -> None:
        self.source = source
        self.target = target
        #: dbt macro name -> confidence tier for this pair. A callable, so nothing
        #: is probed for a project without a macro-backed finding.
        self.macro_confidence = macro_confidence
        source_tokenizer = Dialect.get_or_raise(source).tokenizer_class
        target_tokenizer = Dialect.get_or_raise(target).tokenizer_class
        self._function_tokens = Dialect.get_or_raise(source).parser_class.FUNC_TOKENS
        self._foreign_identifier_quotes = _quotes(source_tokenizer.IDENTIFIERS) - _quotes(target_tokenizer.IDENTIFIERS)
        self._foreign_string_quotes = _quotes(source_tokenizer.QUOTES) - _quotes(target_tokenizer.QUOTES)

    def find(self, text: str) -> list[Match]:
        if self.source == self.target:
            return []
        masked = MaskedSql(text)
        try:
            tokens = sqlglot.tokenize(masked.text, read=self.source)
        except SqlglotError:
            return [self._match(text, 0, 0, "file not checked", "sqlglot could not read this file, check it by hand")]
        guarded = target_guarded_spans(text)
        matches = [*self._quotes(masked, tokens), *self._expressions(masked, tokens)]
        return sorted((m for m in matches if not inside_spans(m.start, guarded)), key=lambda m: (m.start, m.end))

    # -- quoting ---------------------------------------------------------------

    def _quotes(self, masked: MaskedSql, tokens: list[Token]) -> Iterator[Match]:
        for token in tokens:
            quote = masked.text[token.start]
            if token.token_type is TokenType.IDENTIFIER and quote in self._foreign_identifier_quotes:
                kind, macro = f"{quote}identifier{quote}", f"adapter.quote('{token.text}')"
            elif token.token_type is TokenType.STRING and quote in self._foreign_string_quotes:
                kind, macro = f"string literal in {quote}", "use single quotes"
            else:
                continue
            start, end = masked.original_offset(token.start), masked.original_offset(token.end) + 1
            yield self._match(masked.original, start, end, kind, macro)

    # -- calls and casts -------------------------------------------------------

    def _expressions(self, masked: MaskedSql, tokens: list[Token]) -> Iterator[Match]:
        """Innermost first: a call already checked is replaced by a placeholder in
        the one enclosing it, so each problem is reported once, where it is."""
        text = masked.text
        checked: list[tuple[int, int, str]] = [
            (t.start, t.end + 1, masked.stash(text[t.start : t.end + 1]))
            for t in tokens
            if text[t.start] in self._foreign_identifier_quotes | self._foreign_string_quotes
            and t.token_type in (TokenType.IDENTIFIER, TokenType.STRING)
        ]
        for start, end, name in sorted(self._spans(tokens, text), key=lambda s: s[1] - s[0]):
            fragment, cursor = "", start
            outermost = [c for c in checked if start <= c[0] and c[1] <= end]
            outermost = [c for c in outermost if not any(o != c and o[0] <= c[0] and c[1] <= o[1] for o in outermost)]
            for inner_start, inner_end, placeholder in sorted(outermost):
                fragment += text[cursor:inner_start] + placeholder
                cursor = inner_end
            fragment += text[cursor:end]
            checked.append((start, end, masked.stash(text[start:end])))

            problem = self._check(fragment, name)
            if problem:
                kind, macro, support, confidence = problem
                yield self._match(
                    masked.original,
                    masked.original_offset(start),
                    masked.original_offset(end - 1) + 1,
                    kind,
                    masked.restore(macro),
                    support,
                    confidence,
                )

    def _spans(self, tokens: list[Token], text: str) -> Iterator[tuple[int, int, str]]:
        closing = _matching_tokens(tokens)
        for i, token in enumerate(tokens):
            previous = tokens[i - 1].token_type if i else None
            if token.token_type is TokenType.DCOLON:
                operand = _operand_start(tokens, i - 1, closing)
                last = i + 1
                if last + 1 < len(tokens) and last + 1 in closing:
                    last = closing[last + 1]
                if operand is not None and last < len(tokens):
                    yield tokens[operand].start, tokens[last].end + 1, "::"
                continue
            if i + 1 not in closing or tokens[i + 1].token_type is not TokenType.L_PAREN:
                continue
            name = text[token.start : token.end + 1]
            if (
                token.token_type not in self._function_tokens
                or name.upper() in _NOT_FUNCTIONS
                or name.startswith(PLACEHOLDER_PREFIX)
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

    def _check(self, fragment: str, name: str) -> tuple[str, str, str, str] | None:
        kind = "expr::type" if name == "::" else f"{name.upper()}(...)"
        node = _parse(fragment, self.source)
        if node is None:
            macro = "sqlglot could not parse this expression, check it by hand"
            return kind, macro, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT
        if isinstance(node, exp.Cast):
            kind = f"{'::' if name == '::' else name.lower() + '(... as '}{node.to.sql(self.source).lower()}"
            kind += "" if name == "::" else ")"

        unreliable = bool(node.find(*_UNRELIABLE_NODES)) or bool(_UNRELIABLE_TYPES & _words(fragment, self.source))
        translated = None if unreliable else _generate(node, self.target)
        if translated is not None and not node.find(exp.Anonymous) and self._reads_the_same(fragment, name, translated):
            return None

        macro_name = None if unreliable else MACRO_BY_NODE.get(type(node))
        if macro_name:
            macro = f"dbt.{_SIGNATURES[macro_name]}"
            return kind, macro, SUPPORT_MANUAL, self.macro_confidence(macro_name)
        if isinstance(node, (exp.Anonymous, exp.Dot)):
            macro = f"function unknown to sqlglot, check that {self.target} has it"
        else:
            macro = translated or NO_EQUIVALENT
        return kind, macro, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT

    def _reads_the_same(self, fragment: str, name: str, translated: str) -> bool:
        if name == "::" and self.target not in _DOUBLE_COLON_DIALECTS:
            return False
        as_target = _parse(fragment, self.target)
        if as_target is None:
            return False
        # Case-insensitive: some dialects keep a function name as it was typed.
        if (_generate(as_target, self.target) or "").upper() != translated.upper():
            return False
        return _words(fragment, self.source) <= _words(translated, self.target)

    @staticmethod
    def _match(
        text: str,
        start: int,
        end: int,
        kind: str,
        macro: str,
        support: str = SUPPORT_NO_MACRO,
        confidence: str = CONFIDENCE_SQLGLOT,
    ) -> Match:
        return Match(
            line=text.count("\n", 0, start) + 1,
            snippet=text[start:end],
            macro=macro,
            kind=kind,
            support=support,
            confidence=confidence,
            start=start,
            end=end,
        )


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
def _parse(sql: str, dialect: str) -> exp.Expr | None:
    try:
        node = sqlglot.parse_one(sql, read=dialect)
    except SqlglotError:
        return None
    # A fragment is one expression; anything else means it was misread.
    return None if isinstance(node, exp.Command) else node


def _generate(node: exp.Expr, dialect: str) -> str | None:
    """`node` in `dialect`, or None if sqlglot says it can't express it there."""
    logger = logging.getLogger("sqlglot")
    level = logger.level
    logger.setLevel(logging.ERROR)
    try:
        return node.sql(dialect, unsupported_level=ErrorLevel.RAISE)
    except SqlglotError:
        return None
    finally:
        logger.setLevel(level)


@lru_cache(maxsize=4096)
def _words(sql: str, dialect: str) -> frozenset[str]:
    """Every name and keyword in `sql`, string contents and numbers left out."""
    ignored = {TokenType.STRING, TokenType.RAW_STRING, TokenType.NUMBER}
    return frozenset(
        t.text.upper()
        for t in sqlglot.tokenize(sql, read=dialect)
        if t.token_type not in ignored and t.text.replace("_", "a").isalnum()
    )
