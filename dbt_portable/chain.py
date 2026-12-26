"""From the SQL executed on the source for a case to the SQL executed on the target for it.

Both returned BigQuery's values on the same rows, so one can replace the other. A column of the
case stands for any argument; everything else has to be the same.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import lru_cache

import sqlglot
from sqlglot import exp
from sqlglot.tokens import TokenType

from dbt_portable.constants import CONFIDENCE_EMULATOR, CONFIDENCE_ORDER, CONFIDENCE_RUN
from dbt_portable.evidence import EVIDENCE_PATH, _bundled
from dbt_portable.sql_detector import parse

#: The columns of conformance/cases.yml, with their types.
CASE_COLUMNS = {
    **dict.fromkeys(("id", "g", "n", "m", "e"), "int64"),
    **dict.fromkeys(("s", "p", "q", "j", "ymd", "label", "moment"), "string"),
    **{"f": "float64", "x": "numeric", "b": "bool"},
    **dict.fromkeys(("d", "d2"), "date"),
    **dict.fromkeys(("t", "u"), "timestamp"),
}
#: A key of a JSON path that can be another one: `'$.k'`, `'k'` or `:k`, without quotes in it.
_KEY = "key "
_PLAIN_KEY = re.compile(r"[A-Za-z_]\w*")
_BELOW_A_DAY = {"HOUR", "MINUTE", "SECOND", "MILLISECOND", "MICROSECOND"}
_ON_DATES = (
    exp.DateTrunc, exp.TimestampTrunc, exp.DateAdd, exp.DateSub, exp.TsOrDsAdd, exp.TimestampAdd, exp.TimestampSub,
    exp.DateDiff, exp.TimestampDiff, exp.TsOrDsDiff, exp.LastDay, exp.Interval, exp.Add, exp.Sub, exp.TimeToStr, exp.ToChar,
)  # fmt: skip
_NUMBERS = {"int64", "numeric", "float64"}

Types = dict[str, str]
#: Column or literal of the case -> what stands there in the model.
Bindings = dict[str, exp.Expr]


@dataclass(frozen=True)
class Link:
    sql: str
    confidence: str
    #: What stands for the columns of the case: the rest was read with it.
    arguments: tuple[exp.Expr, ...] = field(default=(), compare=False)


@dataclass(frozen=True)
class _Template:
    #: A case of cases.yml, or the number of an entry of equivalents.json.
    case: str
    node: exp.Expr
    sql: str


@lru_cache(maxsize=1)
def _equivalents() -> list[dict]:
    path = EVIDENCE_PATH.with_name("equivalents.json")
    return json.loads(path.read_text(encoding="utf-8"))["entries"] if path.exists() else []


@lru_cache(maxsize=16)
def _written(dialect: str) -> dict[str, str]:
    """case -> the SQL to write on this dialect."""
    listed = {entry.get("case", f"#{i}"): entry[dialect][0] for i, entry in enumerate(_equivalents()) if dialect in entry}
    functions = _bundled().get(dialect, {}).get("functions", {}).values()
    return listed | {case: sql for f in functions if f["step"] for case, sql in f["cases"].items()}


@lru_cache(maxsize=16)
def _templates(source: str) -> dict[str, tuple[_Template, ...]]:
    """By the type of the root node, to look at a few only."""
    known = [(case, sql) for case, sql in _written(source).items() if not case.startswith("#")]
    known += [(entry.get("case", f"#{i}"), sql) for i, entry in enumerate(_equivalents()) for sql in entry.get(source, [])]
    found: dict[str, list[_Template]] = {}
    for case, sql in dict.fromkeys(known):
        node = parse(sql, source)
        if node is None:
            continue
        node = _bare(node)
        if "as float64)" in case and isinstance(node, exp.Cast) and node.to.is_type(exp.DType.DECIMAL):
            continue  # the same values, but a DECIMAL isn't a FLOAT64
        if case.startswith("approx_count_distinct(") and isinstance(node, exp.Count):
            continue  # an exact count is a way to write the approximate one, never the reverse
        found.setdefault(type(node).__name__, []).append(_Template(case, node, sql))
    return {name: tuple(templates) for name, templates in found.items()}


def matches(node: exp.Expr | None, source: str) -> Iterator[tuple[_Template, Bindings]]:
    if node is None:
        return
    node = _bare(node)
    for template in _templates(source).get(type(node).__name__, ()):
        bindings: Bindings = {}
        if _match(template.node, node, bindings):
            yield template, bindings


def chain(node: exp.Expr | None, source: str, target: str, types: Types) -> Link | None:
    """The target's SQL, or None: no case has this shape, nothing is proven on the target, or
    the type of a column decides and isn't known."""
    links: list[Link] = []
    wanted: dict[str, set[str]] = {}  # an argument of unknown type -> what the cases take there
    covers: dict[str, set[tuple[str, str]]] = {}  # SQL of the target -> (argument, type) it ran on
    # The same values first: another literal is only accepted when nothing says it exactly.
    # Then the case that says the most: `a / 1000.0` is part of it rather than an argument.
    # Last, between two equals: the case whose columns have the types of these ones.
    found = sorted(matches(node, source), key=lambda m: (_left_to_arguments(m[1]), _other_types(m[1], types)))
    for template, bindings in found:
        if links and _says_less(bindings, links[0].arguments):
            continue
        fits = _fits(template, bindings, source, types)
        if fits is False:
            continue
        if fits is None:
            if links:
                break  # a case that says more was already right
            return None
        for name, value in bindings.items():
            if name in CASE_COLUMNS and kind_of(value, types) is None:
                wanted.setdefault(value.sql(), set()).add(_family(CASE_COLUMNS[name]))
        executed = _written(target).get(template.case)
        sql = _substitute(executed, target, template, bindings, source) if executed else None
        if sql is not None:
            tiers = [CONFIDENCE_EMULATOR if d == "snowflake" else CONFIDENCE_RUN for d in (source, target)]
            links.append(Link(sql, min(tiers, key=CONFIDENCE_ORDER.index), tuple(bindings.values())))
            covers.setdefault(sql, set()).update(
                (value.sql(), _family(CASE_COLUMNS[name])) for name, value in bindings.items() if name in CASE_COLUMNS
            )
            if len(links) == 1 and not wanted and CASE_COLUMNS.keys() >= bindings.keys():
                break  # the case itself, and every type is known
    if not links:
        return None
    open_types = {(value, kind) for value, kinds in wanted.items() if len(kinds) > 1 for kind in kinds}
    if len(set(links)) == 1 or not open_types:
        return links[0]
    # Written alike for every type the argument may have: the type doesn't decide.
    return next((link for link in links if open_types <= covers[link.sql]), None)


def _family(kind: str) -> str:
    return "number" if kind in _NUMBERS else kind


def _says_less(bindings: Bindings, read: tuple[exp.Expr, ...]) -> bool:
    """`toDate32(x)` next to a parsed text: what another case spells out is one argument here."""
    size = sum(len(list(value.walk())) for value in bindings.values())
    return size > sum(len(list(value.walk())) for value in read) and any(
        not isinstance(value, (exp.Column, exp.Literal)) for value in bindings.values()
    )


def _left_to_arguments(bindings: Bindings) -> tuple[int, int]:
    literals = sum(name not in CASE_COLUMNS for name in bindings)
    return literals, sum(len(list(value.walk())) for value in bindings.values())


def _other_types(bindings: Bindings, types: Types) -> int:
    """`toDate32(d)` of a date: the case on a date before the one on a timestamp."""
    return sum(
        name in CASE_COLUMNS and kind_of(value, types) not in (None, CASE_COLUMNS[name]) for name, value in bindings.items()
    )


def kind_of(node: exp.Expr, types: Types) -> str | None:
    from dbt_portable.catalog import kind

    node = _bare(node)
    if isinstance(node, exp.Cast):
        return kind(node.to.sql(), "")
    if isinstance(node, exp.Column):
        return types.get(node.name) or types.get(node.name.lower())
    if isinstance(node, exp.Literal):
        return "string" if node.is_string else "int64" if node.is_int else "numeric"
    if isinstance(node, exp.Div):
        return "numeric"
    if isinstance(node, exp.CurrentDate):
        return "date"
    return None


def _fits(template: _Template, bindings: Bindings, source: str, types: Types) -> bool | None:
    """Whether the arguments have the types of the case. None: it matters and it isn't known."""
    unknown = False
    unit = next((u.name.upper() for n in template.node.walk() if (u := n.args.get("unit")) is not None), "")
    dates = template.node.find(*_ON_DATES) is not None and unit not in _BELOW_A_DAY
    for name, value in bindings.items():
        wanted = CASE_COLUMNS.get(name)
        if wanted is None:
            continue
        found = kind_of(value, types)
        if wanted == "bool" and isinstance(template.node, (exp.Min, exp.Max)) and found != "bool":
            return False  # the smallest of anything else
        rounded = isinstance(template.node, exp.Cast) and template.node.to.this in exp.DataType.INTEGER_TYPES
        divided = _divides(template.node, name)
        # One of the values, whose type is the result's. Seconds: a fraction isn't kept everywhere.
        ranked = isinstance(template.node, (exp.Quantile, exp.UnixToTime))
        numbers = wanted in _NUMBERS and (divided or rounded or ranked)
        if not (numbers or wanted in ("date", "timestamp")):
            continue
        if found is None:
            decides = ranked or _reads_a_number(template.node, name) or (dates and not numbers)
            unknown = unknown or decides or (divided and (rounded or source in ("postgres", "trino")))
        elif {found, wanted} <= {"numeric", "float64"} or ({found, wanted} <= {"date", "timestamp"} and not dates):
            continue
        elif found != wanted:
            return False
    return None if unknown else True


def _reads_a_number(node: exp.Expr, name: str) -> bool:
    """`toDateTime64(n, 3)` on ClickHouse: a number is read too, as seconds."""
    calls = (call for call in node.find_all(exp.Anonymous) if call.name.lower() == "todatetime64")
    return any(isinstance(first := call.expressions[0], exp.Column) and first.name == name for call in calls)


def _divides(node: exp.Expr, name: str) -> bool:
    """Whether this column is divided as it is, without a cast that settles its type."""
    sides = (_bare(side) for division in node.find_all(exp.Div) for side in (division.this, division.expression))
    return any(isinstance(side, exp.Column) and side.name == name for side in sides)


def _bare(node: exp.Expr) -> exp.Expr:
    return node.unnest() if isinstance(node, exp.Paren) else node


def _match(pattern: exp.Expr, node: exp.Expr, bindings: Bindings) -> bool:
    pattern, node = _bare(pattern), _bare(node)
    if isinstance(pattern, exp.Column) and not pattern.table and pattern.name in CASE_COLUMNS:
        if isinstance(node, (exp.Star, exp.Query)) or type(node) is exp.JSONExtract:  # JSON, not a column
            return False
        return bindings.setdefault(pattern.name, node) == node
    if type(pattern) is not type(node):
        return False
    if isinstance(pattern, exp.Literal) and pattern.this != node.this:
        # Another value of the same kind: accepted if the target has it in the same place.
        same_kind = (pattern.is_string, pattern.is_int) == (node.is_string, node.is_int)
        same_kind = same_kind and (pattern.this == "0") == (node.this == "0")
        same_kind = same_kind and "%" not in f"{pattern.this}{node.this}"
        return same_kind and bindings.setdefault(f"literal {pattern.this}", node) == node
    if isinstance(pattern, exp.JSONPathKey) and pattern.this != node.this:
        plain = all(isinstance(key, str) and _PLAIN_KEY.fullmatch(key) for key in (pattern.this, node.this))
        return plain and bindings.setdefault(f"{_KEY}{pattern.this}", key := exp.Literal.string(node.this)) == key
    for name in {*pattern.args, *node.args}:
        left, right = pattern.args.get(name) or None, node.args.get(name) or None
        lefts, rights = (v if isinstance(v, list) else [v] for v in (left, right))
        if len(lefts) != len(rights):
            return False
        for a, b in zip(lefts, rights, strict=True):
            if isinstance(a, exp.Expr) and isinstance(b, exp.Expr):
                if not _match(a, b, bindings):
                    return False
            elif a != b and not (isinstance(a, str) and isinstance(b, str) and a.upper() == b.upper()):
                return False
    return True


def _substitute(sql: str, target: str, template: _Template, bindings: Bindings, source: str) -> str | None:
    """The executed text, with the columns of the case replaced. Its writing isn't touched."""
    values = {name: _argument(node, source) for name, node in bindings.items()}
    literals = {name.removeprefix("literal "): sql for name, sql in values.items() if name.startswith("literal ")}
    for literal in literals:  # it has to be a plain argument, once, everywhere
        in_case = 1 if template.case.startswith("#") else _count(template.case, "bigquery", literal)
        in_source = sum(n.this == literal for n in template.node.find_all(exp.Literal))
        in_target = _count(sql, target, literal)
        repeated = template.case.startswith("#") and bindings[f"literal {literal}"].is_string and bool(literal)
        if (in_case, in_source) != (1, 1) or not (in_target == 1 or (in_target and repeated)):
            return None
    keys = {name.removeprefix(_KEY): node.this for name, node in bindings.items() if name.startswith(_KEY)}
    parts, cursor, renamed = [], 0, 0
    tokens = sqlglot.tokenize(sql, read=target)
    for i, token in enumerate(tokens):
        following = tokens[i + 1].token_type if i + 1 < len(tokens) else None
        lambda_item = i and tokens[i - 1].token_type is TokenType.DOT
        new = None
        for key, other in keys.items():
            if token.token_type is TokenType.STRING and token.text in (key, f"$.{key}"):
                new = f"'{token.text.removesuffix(key)}{other}'"
            elif token.text == key and i and tokens[i - 1].token_type is TokenType.COLON:
                new = other
            renamed += new is not None
        if new is not None:
            pass
        elif token.token_type in (TokenType.STRING, TokenType.NUMBER):
            new = literals.get(token.text)
            digits = (new or "").strip("'")
            if digits.isdigit():  # `interval 1 day` is read as `interval '1' day`
                new = digits if token.token_type is TokenType.NUMBER else f"'{digits}'"
        elif token.text in values and following not in (TokenType.L_PAREN, TokenType.ARROW, TokenType.DOT) and not lambda_item:
            new = values[token.text]
        if new is not None:
            parts += [sql[cursor : token.start], new]
            cursor = token.end + 1
    if keys and (len(keys) > 1 or not renamed):
        return None
    return "".join([*parts, sql[cursor:]])


def _count(sql: str, dialect: str, literal: str) -> int:
    literals = (TokenType.STRING, TokenType.NUMBER)
    return sum(t.text == literal for t in sqlglot.tokenize(sql, read=dialect) if t.token_type in literals)


def _argument(node: exp.Expr, source: str) -> str:
    sql = node.sql(source)
    return f"({sql})" if isinstance(node, (exp.Binary, exp.Unary, exp.Predicate)) and not isinstance(node, exp.Paren) else sql
