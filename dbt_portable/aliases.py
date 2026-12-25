"""What ClickHouse reads in another way in a whole query.

`select n + 1 as n, n * 10 as m`: `n` is the column of the table everywhere, and the alias on ClickHouse, in the other
columns and in the WHERE. With the name of its table, it is the column on every dialect."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from sqlglot import exp
from sqlglot.tokens import Token, TokenType

from dbt_portable.jinja_mask import PLACEHOLDER_PREFIX
from dbt_portable.sql_detector import matching_tokens, parse

#: The name given to a `{{ ref(...) }}` that has none.
SOURCE = "_source"
#: `select a + 1 as b, b * 2 as c`: they read the alias too, when the table has no column `b`.
_COLUMN_THEN_ALIAS = frozenset({"clickhouse", "databricks", "duckdb", "redshift", "snowflake"})
_ENDS = {"UNION", "UNION ALL", "UNION DISTINCT", "INTERSECT", "EXCEPT", "EXCEPT DISTINCT", ";"}
_AFTER_FROM = {"WHERE", "GROUP BY", "HAVING", "QUALIFY", "ORDER BY", "LIMIT", "WINDOW", "OFFSET", "FETCH"}
_JOIN_WORDS = {"JOIN", "LEFT", "RIGHT", "FULL", "INNER", "CROSS"}
_NAMES = (TokenType.VAR, TokenType.IDENTIFIER)


@dataclass(frozen=True)
class Reading:
    """A name that ClickHouse would read as an alias."""

    start: int
    end: int
    name: str
    #: What to write in front of it, or None when the table can't be known.
    table: str | None
    #: The source reads the alias as well, unless the table has a column with this name.
    unsure: bool = False


@dataclass(frozen=True)
class _Table:
    name: str | None
    #: Where to give it a name, when it has none.
    unnamed: tuple[int, int] | None = None


def readings(tokens: list[Token], text: str, source: str) -> tuple[list[Reading], list[tuple[int, int]]]:
    """(the names to write with their table, the tables to name `_source`)"""
    closing = matching_tokens(tokens)
    found: list[Reading] = []
    unnamed: set[tuple[int, int]] = set()
    for i, token in enumerate(tokens):
        if token.token_type is TokenType.SELECT:
            in_this_one, table = _of_a_select(tokens, text, source, closing, i)
            found += in_this_one
            if in_this_one and table.unnamed:
                unnamed.add(table.unnamed)
    return found, sorted(unnamed)


def without_a_name(tokens: list[Token], text: str) -> Iterator[tuple[int, int, str]]:
    """`select items.id from items join orders ...`: in a view, ClickHouse names it `items.id` when two tables have an `id`."""
    closing = matching_tokens(tokens)
    for i, token in enumerate(tokens):
        clauses = _clauses(tokens, closing, i) if token.token_type is TokenType.SELECT else {}
        if "FROM" not in clauses or not _joins(tokens, closing, *clauses["FROM"]):
            continue
        for start, end in _items(tokens, closing, *clauses["SELECT"]):
            inside = [t for t in tokens if start <= t.start < end]
            kinds = [t.token_type for t in inside]
            if len(kinds) >= 3 and kinds[-2] is TokenType.DOT and kinds[-1] in _NAMES and set(kinds) <= {*_NAMES, TokenType.DOT}:
                yield start, end, text[inside[-1].start : inside[-1].end + 1]


def ranges_in_outer_joins(tokens: list[Token], text: str, source: str) -> Iterator[tuple[int, int]]:
    """`left join b on a.id = b.id and b.day <= a.day`: refused there as soon as a missing row has to give NULLs."""
    closing = matching_tokens(tokens)
    for i, token in enumerate(tokens):
        before = {t.text.upper() for t in tokens[max(i - 2, 0) : i]}
        if token.token_type is not TokenType.JOIN or not before & {"LEFT", "RIGHT", "FULL"}:
            continue
        on = j = i + 1
        while j < len(tokens):
            word = tokens[j].text.upper()
            if word == "ON" and on == i + 1:
                on = j + 1
            elif on > i + 1 and (word in {*_AFTER_FROM, *_ENDS, *_JOIN_WORDS} or tokens[j].token_type is TokenType.R_PAREN):
                break
            j = closing.get(j, j) + 1
        if on == i + 1 or on >= j:
            continue
        start, end = tokens[on].start, tokens[j - 1].end + 1
        node = parse(text[start:end], source)
        compared = node.find_all(exp.GT, exp.GTE, exp.LT, exp.LTE, exp.NEQ, exp.Between) if node else ()
        if any(len({column.table for column in test.find_all(exp.Column)}) > 1 for test in compared):
            yield start, end


def old_dates(tokens: list[Token]) -> Iterator[tuple[int, int, str]]:
    """`date '1967-03-15'` gives 1970-01-01 there."""
    for word, value in zip(tokens, tokens[1:], strict=False):
        kind = word.text.upper()
        if kind not in ("DATE", "DATETIME", "TIMESTAMP") or value.token_type is not TokenType.STRING:
            continue
        if re.fullmatch(r"\d{4}-[\d :.T-]+", value.text) and value.text < "1970":
            written = f"toDate32('{value.text}')" if kind == "DATE" else f"toDateTime64('{value.text}', 6, 'UTC')"
            yield word.start, value.end + 1, written


def _joins(tokens: list[Token], closing: dict[int, int], first: int, end: int) -> bool:
    i = first
    while i < end:
        if tokens[i].token_type in (TokenType.JOIN, TokenType.COMMA):
            return True
        i = closing.get(i, i) + 1
    return False


def _of_a_select(
    tokens: list[Token], text: str, source: str, closing: dict[int, int], select: int
) -> tuple[list[Reading], _Table]:
    clauses = _clauses(tokens, closing, select)
    items = [(start, end, parse(text[start:end], source)) for start, end in _items(tokens, closing, *clauses["SELECT"])]
    renamed: dict[str, int] = {}
    unsure = set()  # nothing says that the table has this column too
    for at, (_, _, node) in enumerate(items):
        if not isinstance(node, exp.Alias) or (isinstance(node.this, exp.Column) and node.this.name == node.alias):
            continue
        if source in _COLUMN_THEN_ALIAS and not any(name == node.alias for name, _, _ in _columns(node.this)):
            unsure.add(node.alias)
        renamed[node.alias] = at
    if not renamed:
        return [], _Table(None)
    read = [
        (start + a, start + b, name)
        for at, (start, _, node) in enumerate(items)
        if node is not None
        for name, a, b in _columns(node.this if isinstance(node, exp.Alias) else node)
        if renamed.get(name, at) != at
    ]
    if where := clauses.get("WHERE"):
        start, end = tokens[where[0]].start, tokens[where[1] - 1].end + 1
        node = parse(text[start:end], source)
        read += [(start + a, start + b, name) for name, a, b in _columns(node) if name in renamed] if node else []
    if not read:
        return [], _Table(None)
    table = _table(tokens, closing, *clauses["FROM"]) if "FROM" in clauses else _Table(None)
    if all(name in unsure for _, _, name in read):
        table = _Table(None)
    return [Reading(a, b, name, table.name, name in unsure) for a, b, name in read], table


def _columns(node: exp.Expr) -> Iterator[tuple[str, int, int]]:
    """The columns written without their table, and where. Not those of a query inside."""
    for column in node.find_all(exp.Column):
        place = column.this.meta if isinstance(column.this, exp.Identifier) else {}
        inside = column.find_ancestor(exp.Query)
        if column.table or "start" not in place or (inside is not None and inside is not node):
            continue
        yield column.name, place["start"], place["end"] + 1


def _clauses(tokens: list[Token], closing: dict[int, int], select: int) -> dict[str, tuple[int, int]]:
    """The tokens of each clause, without its keyword: `{"SELECT": (4, 9), "FROM": (10, 11)}`."""
    found: dict[str, tuple[int, int]] = {}
    name, first, i = "SELECT", select + 1, select + 1
    while i < len(tokens):
        word = tokens[i].text.upper()
        ends = word in _ENDS or tokens[i].token_type is TokenType.R_PAREN
        # Not the one of `a is distinct from b`.
        starts = word in _AFTER_FROM or (word == "FROM" and tokens[i - 1].token_type is not TokenType.DISTINCT)
        if ends or starts:
            found.setdefault(name, (first, i))
            if ends:
                return found
            name, first = word, i + 1
        i = closing.get(i, i) + 1
    found.setdefault(name, (first, len(tokens)))
    return found


def _items(tokens: list[Token], closing: dict[int, int], first: int, end: int) -> Iterator[tuple[int, int]]:
    start = i = first + (first < end and tokens[first].token_type is TokenType.DISTINCT)
    while i <= end:
        if i == end or tokens[i].token_type is TokenType.COMMA:
            if i > start:
                yield tokens[start].start, tokens[i - 1].end + 1
            start = i + 1
        i = closing.get(i, i) + 1


def _table(tokens: list[Token], closing: dict[int, int], first: int, end: int) -> _Table:
    """The only table of the FROM. No name when there are several: the column could come from any."""
    if first >= end:
        return _Table(None)
    last = closing.get(first, first)
    query = last != first
    while not query and last + 2 < end and tokens[last + 1].token_type is TokenType.DOT:
        last += 2
    rest = tokens[last + 1 : end]
    if rest and rest[0].token_type is TokenType.ALIAS:
        rest = rest[1:]
    if len(rest) == 1 and rest[0].token_type in _NAMES:
        return _Table(rest[0].text)
    if rest or tokens[first].token_type not in (*_NAMES, TokenType.L_PAREN):
        return _Table(None)
    if query or tokens[last].text.startswith(PLACEHOLDER_PREFIX):
        return _Table(SOURCE, (tokens[first].start, tokens[last].end + 1))
    return _Table(tokens[last].text)
