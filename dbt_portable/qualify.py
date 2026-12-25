"""QUALIFY where the target doesn't have it: a subquery that computes the condition, and a query around it that
filters. sqlglot has one too, but with a LIMIT, a DISTINCT or a reused alias it gives other rows.

Whatever could give other rows or other columns is left to a human, with the reason."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from sqlglot import exp
from sqlglot.tokens import Token, TokenType

from dbt_portable.constants import CONFIDENCE_EMULATOR, CONFIDENCE_RUN, KEPT, ROWS
from dbt_portable.evidence import NATIVE, Verdict
from dbt_portable.jinja_mask import PLACEHOLDER_PREFIX
from dbt_portable.sql_detector import matching_tokens, parse

#: What `conformance/queries.py` executed, by source then target.
QUERIES_PATH = Path(__file__).parent / "queries.json"
#: The same with `coexist`: one text, by source then by dialect that ran it, the source included.
EVERYWHERE_PATH = Path(__file__).parent / "queries_everywhere.json"

_SET_OPERATIONS = {TokenType.UNION, TokenType.INTERSECT, TokenType.EXCEPT}
_AFTER = {"ORDER BY", "LIMIT", "OFFSET", "FETCH", "WINDOW"}
_TAG = re.compile(r"\{%-?\s*(\w+)")
_OPENING = {"if", "for", "macro", "call", "filter"}
#: `qualify n = 1`, where `n` is an alias and a column: DuckDB and Snowflake answered with the column.
READS_THE_ALIAS = frozenset({"bigquery", "clickhouse"})

ANY_OF_THEM = "Nothing in the ORDER BY tells the rows of a group apart: the source keeps any of them, and so does the target."
_SAME_NAME = "If the table already has a column named {names}, {source} filters on that column and the target on the alias."


@dataclass(frozen=True)
class Qualify:
    #: Offsets of the whole SELECT, of its FROM, and of `qualify`.
    start: int
    source: int
    clause: int
    #: Offsets of the condition.
    condition: int
    end: int
    #: What the outer query selects.
    names: tuple[str, ...] = ()
    #: The condition only reads aliases: it goes to the outer query as it is.
    outside: bool = False
    after_comma: bool = False
    caveat: str = ""
    #: Why it is left to a human, and what to write.
    advice: str = ""

    def write(self, fragment: Callable[[int, int], str]) -> str:
        """`fragment` gives the text between two offsets, with what is in it already converted."""
        condition = fragment(self.condition, self.end)
        kept = "" if self.outside else f"{'' if self.after_comma else ', '}({condition}) as {KEPT}\n"
        # The author's own SQL, moved around: nothing is executed here.
        return (
            f"select {', '.join(self.names)}\nfrom (\n{fragment(self.start, self.source).rstrip()}\n{kept}"  # nosec B608
            f"{fragment(self.source, self.clause).rstrip()}\n) as {ROWS}\nwhere {condition if self.outside else KEPT}"
        )


def executed_queries(source: str, target: str) -> Verdict | None:
    """None when the queries weren't executed for these two, or when one gave other rows."""
    return _verdict(QUERIES_PATH, source, target)


def executed_everywhere(source: str, dialect: str) -> Verdict | None:
    """The same for the text of `coexist`, which `source` runs too."""
    return _verdict(EVERYWHERE_PATH, source, dialect)


def _verdict(path: Path, source: str, target: str) -> Verdict | None:
    result = _executed(path).get(source, {}).get(target)
    if result is None or result["different"]:
        return None
    confidence = CONFIDENCE_EMULATOR if result["emulator"] else CONFIDENCE_RUN
    return Verdict(NATIVE, confidence, engine=result["engine"], date=result["date"])


@lru_cache(maxsize=2)
def _executed(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def qualifies(
    tokens: list[Token],
    text: str,
    source: str,
    target: str,
    restore: Callable[[str], str],
    reserved: frozenset[str],
    loses_quotes: Callable[[str], bool],
    everywhere: tuple[str, ...] = (),
) -> list[Qualify]:
    """Every QUALIFY of the file. `restore` gives back the Jinja behind a placeholder. `loses_quotes`: whether a
    name in quotes is written without them. `everywhere`: the dialects that run the same text, with `coexist`."""
    closing = matching_tokens(tokens)
    found = [i for i, token in enumerate(tokens) if token.token_type is TokenType.QUALIFY]
    reader = _Reader(tokens, text, source, target, restore, reserved, loses_quotes, everywhere, closing)
    return [reader.read(i) for i in found]


class _Manual(Exception):
    """Left to a human: the message is the advice."""


@dataclass(frozen=True)
class _Reader:
    tokens: list[Token]
    text: str
    source: str
    target: str
    restore: Callable[[str], str]
    reserved: frozenset[str]
    loses_quotes: Callable[[str], bool]
    everywhere: tuple[str, ...]
    closing: dict[int, int]

    def read(self, i: int) -> Qualify:
        clause = self.tokens[i]
        end = self._end(i)
        try:
            return self._read(i, end)
        except _Manual as reason:
            last = self.tokens[end].end + 1
            return Qualify(clause.start, clause.start, clause.start, clause.end + 1, last, advice=str(reason))

    def _end(self, i: int) -> int:
        """The last token of the condition."""
        j = i + 1
        while j < len(self.tokens):
            token = self.tokens[j]
            if token.token_type in (TokenType.R_PAREN, TokenType.SEMICOLON, *_SET_OPERATIONS) or token.text.upper() in _AFTER:
                break
            j = self.closing.get(j, j) + 1
        return max(j - 1, i)

    def _select(self, i: int) -> int | None:
        """The SELECT this clause belongs to."""
        opening = {b: a for a, b in self.closing.items()}
        j = i - 1
        while j >= 0:
            j = opening.get(j, j)
            if self.tokens[j].token_type is TokenType.SELECT:
                return j
            if self.tokens[j].token_type is TokenType.L_PAREN and j not in self.closing:
                return None
            if self.tokens[j].token_type is TokenType.L_PAREN and self.closing[j] > i:
                return None
            j -= 1
        return None

    def _from(self, select: int, i: int) -> int | None:
        j = select + 1
        while j < i:
            # Not the one of `a is distinct from b`.
            if self.tokens[j].token_type is TokenType.FROM and self.tokens[j - 1].token_type is not TokenType.DISTINCT:
                return j
            j = self.closing.get(j, j) + 1
        return None

    def _read(self, i: int, last: int) -> Qualify:
        tokens, text = self.tokens, self.text
        select = self._select(i)
        origin = None if select is None else self._from(select, i)
        if select is None or origin is None or last == i:
            raise _Manual("filter on the window function in an outer SELECT")
        start, source = tokens[select].start, tokens[origin].start
        clause, condition, end = tokens[i].start, tokens[i + 1].start, tokens[last].end + 1
        if last + 1 < len(tokens) and tokens[last + 1].text.upper() in _AFTER:
            raise _Manual(
                f"{tokens[last + 1].text.upper()} comes after the filter: put it in the outer SELECT, or it applies to rows "
                "that QUALIFY removes"
            )
        if tokens[select + 1].token_type is TokenType.DISTINCT:
            raise _Manual("DISTINCT comes after the filter: put it in the outer SELECT, or duplicates may stay")
        if KEPT in text or ROWS in text:
            raise _Manual(f"the file already uses the name {KEPT} or {ROWS}")
        columns, filtered = text[start:source], text[condition:end]
        if self._has_block(columns) or self._has_block(filtered) or not self._balanced(text[source:clause]):
            raise _Manual("Jinja decides the columns or the condition: write the outer SELECT by hand")
        after_comma = tokens[origin - 1].token_type is TokenType.COMMA
        if after_comma:
            columns = text[start : tokens[origin - 1].start]
        plain, others, names = self._columns(columns)
        return Qualify(
            start,
            source,
            clause,
            condition,
            end,
            names,
            after_comma=after_comma,
            **self._condition(filtered, plain, others),
        )

    def _has_block(self, sql: str) -> bool:
        return "{%" in self.restore(sql)

    def _balanced(self, sql: str) -> bool:
        depth = 0
        for word in _TAG.findall(self.restore(sql)):
            if word in ("else", "elif") and depth == 0:
                return False
            depth += (word in _OPENING) - word.startswith("end")
            if depth < 0:
                return False
        return depth == 0

    def _columns(self, sql: str) -> tuple[set[str], dict[str, exp.Expr], tuple[str, ...]]:
        """(columns given under their own name, alias -> its expression, the names as the outer query writes them)."""
        node = parse(sql, self.source)
        if not isinstance(node, exp.Select) or not node.expressions:
            raise _Manual("filter on the window function in an outer SELECT")
        plain: set[str] = set()
        others: dict[str, exp.Expr] = {}
        names = []
        for column in node.expressions:
            if column.is_star:
                raise _Manual("list the columns instead of `*`: an outer SELECT would also give the one it filters on")
            inner = column.this if isinstance(column, exp.Alias) else column
            identifier = column.args.get("alias") if isinstance(column, exp.Alias) else column.this
            if not isinstance(column, (exp.Alias, exp.Column)) or not isinstance(identifier, exp.Identifier):
                raise _Manual("give a name to every column: an outer SELECT has to ask for them")
            if identifier.name.startswith(PLACEHOLDER_PREFIX):
                raise _Manual("Jinja decides the columns: write the outer SELECT by hand")
            name = identifier.name.lower()
            if name in plain or name in others:
                raise _Manual(f"`{identifier.name}` is given twice: an outer SELECT can't tell them apart")
            if isinstance(inner, exp.Column) and inner.name.lower() == name:
                plain.add(name)
            else:
                others[name] = inner
            names.append(self._written(identifier))
        return plain, others, tuple(names)

    def _written(self, identifier: exp.Identifier) -> str:
        name = identifier.name
        if identifier.quoted and self.loses_quotes(name):  # the inner query writes it without them
            return name
        if not identifier.quoted and name.lower() not in self.reserved:
            return name
        # `user` alone is who is connected.
        quoted = exp.to_identifier(name if identifier.quoted else name.lower(), quoted=True)
        written = quoted.sql(self.target)
        # BigQuery reads `"user"` as a text. Snowflake stores `as user` as USER, which `"user"` doesn't find.
        folded = not identifier.quoted and "snowflake" in self.everywhere
        if folded or any(quoted.sql(dialect) != written for dialect in self.everywhere):
            raise _Manual(f"`{name}` needs quotes, which these dialects don't write the same way: give it a plain alias")
        return written

    def _condition(self, sql: str, plain: set[str], others: dict[str, exp.Expr]) -> dict:
        node = parse(sql, self.source)
        if node is None:
            raise _Manual("filter on the window function in an outer SELECT")
        columns = list(node.find_all(exp.Column))
        aliased = sorted({c.name.lower() for c in columns if not c.table and c.name.lower() in others})
        shown = ", ".join(f"`{name}`" for name in aliased)
        windows = list(node.find_all(exp.Window))
        if not aliased:
            return {"caveat": ANY_OF_THEM if any(map(_any_row, windows)) else ""}
        if windows or not all(others[name].find(exp.Window) for name in aliased):
            raise _Manual(
                f"{shown} is an alias of this SELECT, and may also be a column: write the expression instead, or filter in an "
                "outer SELECT"
            )
        if any(c.table or c.name.lower() not in plain | set(others) for c in columns):
            raise _Manual(f"{shown} is an alias, and the other columns aren't selected: filter in an outer SELECT")
        caveats = [] if self.source in READS_THE_ALIAS else [_SAME_NAME.format(names=shown, source=self.source)]
        if caveats and self.everywhere:  # the source would answer differently
            raise _Manual(
                f"if the table has a column named {shown}, {self.source} filters on it, and an outer SELECT on the alias: "
                "write the window function in the condition"
            )
        if any(_any_row(w) for name in aliased for w in others[name].find_all(exp.Window)):
            caveats.append(ANY_OF_THEM)
        return {"outside": True, "caveat": " ".join(caveats)}


def _any_row(window: exp.Window) -> bool:
    """`row_number()` whose ORDER BY says nothing more than its PARTITION BY."""
    if not isinstance(window.this, exp.RowNumber) or window.args.get("alias"):
        return False
    order = window.args.get("order")
    keys = {key.sql().lower() for key in window.args.get("partition_by") or []}
    return all(term.this.sql().lower() in keys for term in order.expressions) if order else True
