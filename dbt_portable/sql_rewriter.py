"""Finds and rewrites non-portable SQL, for one source dialect and any number of targets.

For each expression, in this order and without skipping a step:
  1. the dbt cross-database macro, if its arguments map safely and it does the right
     thing on every dialect involved;
  2. sqlglot's translation, only once it has compiled on every dialect. Where a macro
     exists but isn't safe, only what was executed (evidence.py);
  3. a hand-written rewrite, only with evidence from a real execution (dialects/);
  4. a strategy registered by the project (registry.py), once it has compiled too.
Otherwise it is only reported.

`coexist` keeps the source working next to the targets: `{% if target.type == ... %}`.
`migrate` writes the target's version alone, with the SQL a dbt macro renders there rather
than the macro. Detection is the same either way.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.tokens import Token, TokenType

from dbt_portable.aliases import SOURCE, Reading, old_dates, ranges_in_outer_joins, readings, without_a_name
from dbt_portable.chain import Link, chain, kind_of
from dbt_portable.constants import (
    CAST_TYPE_CANDIDATES,
    CONFIDENCE_ORDER,
    CONFIDENCE_RUN,
    CONFIDENCE_SQLGLOT,
    DECIMAL_KEEPS_FRACTION,
    SUPPORT_HARDCODED,
    SUPPORT_MANUAL,
    SUPPORT_NATIVE,
    SUPPORT_NO_MACRO,
    SUPPORT_REGISTERED,
    SUPPORT_SQLGLOT_FALLBACK,
)
from dbt_portable.dialects import dialect_sql, from_unnest
from dbt_portable.evidence import (
    MACRO,
    NATIVE,
    SQLGLOT,
    UNCHANGED,
    Evidence,
    Verdict,
    bundled_evidence,
    can_be_executed,
    function_key,
    measured,
)
from dbt_portable.findings import Match
from dbt_portable.jinja_mask import MaskedSql, inside_spans, target_guarded_spans
from dbt_portable.proposal import proposal
from dbt_portable.qualify import Qualify, executed_everywhere, executed_queries, qualifies
from dbt_portable.reading import Difference, difference, never_executed
from dbt_portable.rules_base import Rule, Strategy
from dbt_portable.sql_detector import (
    CONDITION,
    DIVISION,
    DOUBLE_COLON_DIALECTS,
    INTERVAL,
    NO_EQUIVALENT,
    SUBTRACTION,
    Problem,
    SqlDetector,
    condition_spans,
    division_spans,
    expression_spans,
    generate,
    interval_spans,
    minus_spans,
    order_spans,
    parse,
    shape_spans,
    star_spans,
    today_spans,
    window_spans,
)

_ABSTRACT_TYPES = {
    exp.DType.BIGINT: "int64",
    exp.DType.BOOLEAN: "bool",
    exp.DType.DATE: "date",
    exp.DType.DECIMAL: "numeric",
    exp.DType.DOUBLE: "float64",
    exp.DType.TEXT: "string",
    exp.DType.TIMESTAMP: "timestamp",
    exp.DType.TIMESTAMPTZ: "timestamp",
    exp.DType.VARCHAR: "string",
}
#: Where NULLs go for `order by a`: they are the smallest value, the largest, or always last.
_NULLS = {"bigquery": "smallest", "postgres": "largest", "snowflake": "largest", "redshift": "largest"}
_NULLS |= {"databricks": "smallest", "clickhouse": "last", "duckdb": "last", "trino": "last"}
#: The function under which `conformance/run.py` stores what it saw of it.
NULLS_ORDER = "OrderBy nulls"
_PLACEHOLDER = re.compile(r"(__jinja_\d+__)")
#: `unnest(a) as x with offset`: BigQuery alone reads it.
_WITH_OFFSET = re.compile(r"\s*(?:(?:as\s+)?(?!with\b)\w+\s+)?with\s+offset\b", re.IGNORECASE)
_FRAME = re.compile(r"\b(?:rows|range|groups)\b", re.IGNORECASE)
_DIRECTION = re.compile(r"\s+(?:asc|desc)$", re.IGNORECASE)
_ORDERED = re.compile(r"\border\s+by\b", re.IGNORECASE)
#: The alias in `unnest(a) as x`.
_ALIAS = re.compile(r"\s+(?:as\s+)?([a-z_]\w*)\b(?!\s*\()", re.IGNORECASE)
_OVER = re.compile(r"\s*over\b", re.IGNORECASE)
#: `cast(null as {{ dbt.type_string() }})` or `null::{{ dbt.type_string() }}`, once masked.
_TYPED_NULL = re.compile(r"cast\s*\(\s*null\s+as\s+(__jinja_\d+__)\s*\)|null\s*::\s*(__jinja_\d+__)", re.IGNORECASE)
_DBT_TYPE = re.compile(r"\{\{\s*dbt\.type_\w+\(\s*\)\s*\}\}")
#: The type at the end of `cast(a as {{ dbt.type_float() }})` or `a::{{ dbt.type_float() }}`, once masked.
_CAST_TYPE = re.compile(r"(?:\bas\s+(__jinja_\d+__)\s*\)|::\s*(__jinja_\d+__))$", re.IGNORECASE)
_DBT_FLOAT = re.compile(r"\{\{\s*dbt\.type_float\(\s*\)\s*\}\}")
#: `dbt.type_float()` has 4 bytes there, 8 on the others: 16777217 becomes 16777216.
_SHORT_FLOAT = frozenset({"clickhouse", "duckdb"})
_PLAIN_NAME = re.compile(r"[A-Za-z_]\w*")
#: Can't be a name without quotes on at least one dialect, though sqlglot reads them as one.
_RESERVED = frozenset(
    """
    account all analyse analyze and any array as asc asymmetric at authorization between both by case cast
    check collate column connection constraint create cross cube current current_date current_time
    current_timestamp current_user database default deferrable delete desc distinct do drop else end except
    exists extract false fetch following for foreign from full grant group grouping groups gscluster having if
    ilike in increment initially inner insert intersect interval into is issue join lateral leading left like
    limit localtime localtimestamp merge minus natural new no not null of offset on only or order organization
    outer over partition placing prepare primary proto qualify range recursive references regexp respect
    returning revoke right rlike rollup row rows sample schema select session_user set skip some start struct
    symmetric table tablesample then to trailing treat trigger true try_cast type unbounded union unique
    unnest update user using value values variadic view when whenever where window with within
    """.split()  # noqa: SIM905
)
#: Read from each engine's documentation, and refused by the others when they run.
_HAS_QUALIFY = frozenset({"bigquery", "clickhouse", "databricks", "duckdb", "redshift", "snowflake"})
#: How each writes BigQuery's `* except (a)`. `* replace (...)` has the same name on all of them.
_STAR_EXCEPT = {"clickhouse": "except", "duckdb": "exclude", "snowflake": "exclude"}
_ORDER = "order by"
_QUALIFY = "qualify"
_NAMED = "a table or a column that needs a name"
RANGE = (
    "clickhouse refuses a comparison between the two tables in an outer join with join_use_nulls: for the last row before "
    "a date, write `asof left join`, and keep a single comparison"
)
ALIAS_FIRST = "If the table has a column with this name, ClickHouse reads the alias, and the other dialect the column."
NOT_NULLABLE = "Without a row there, ClickHouse gives 0 or '' for a column that isn't Nullable, this target gives NULL."
_THE_FIRST = re.compile(r"\s*\)\s*\[\s*(?:safe_)?offset\s*\(\s*0\s*\)\s*\]", re.IGNORECASE)
#: 867.285 rounds to 867.29 as a NUMERIC and to 867.28 as a FLOAT64, which holds a little less.
HALFWAY = (
    "BigQuery divides a NUMERIC exactly and a FLOAT64 approximately, this target not always the same way: "
    "a value exactly halfway can be rounded to the other side, 0.01 apart for 2 decimals."
)
#: `ceil(2.1 / 0.7)` is 3 in decimal and 4 in floating point, so it depends on the side that divides.
ON_THE_EDGE = (
    "The two dialects don't divide or average decimals the same way (floating point on DuckDB and Snowflake's emulator, "
    "truncated on ClickHouse): a value on the edge can be cut one step lower or higher. "
    "On DuckDB 2.0, `decimal_division(a, b, 10)` keeps a division exact."
)
#: They agree with each other.
_EXACT_DECIMALS = frozenset({"bigquery", "postgres", "trino"})
#: Operators of Postgres, and those each target runs with the same value: executed on 2026-12-27. A target that isn't
#: listed, such as BigQuery, was never measured: all of them are reported there.
_POSTGRES_OPERATORS = frozenset(
    ["#>", "#>>", "@>", "<@", "&&", "~*", "!~", "!~*", "~~", "!~~", "!~~*", "<<", ">>", "&", "|", "#"]
)
_RUNS_ALIKE = {
    "duckdb": frozenset(["@>", "<@", "&&", "~*", "!~", "!~*", "~~", "!~~", "!~~*", "<<", ">>", "&", "|"]),
    "snowflake": frozenset(["~*", "!~*", "~~", "<<", ">>", "&", "|"]),
    "trino": frozenset(),
    "clickhouse": frozenset({"~~"}),
}
#: What still shows an operator once written: `not (a ~ b)` for `!~`, and `a ^ 3` for `#`, which ClickHouse can't read.
_STILL_THERE = {"!~": ("~",), "!~*": ("~*",), "!~~": ("~~",), "!~~*": ("~~*",), "#": ("#", "^")}
TRUNCATED = (
    "ClickHouse keeps the decimals of the first argument of a decimal division and drops the rest: 2.00 / 3 is 0.66. "
    "Cast the first argument to more decimals."
)
AVERAGE_ON_TRINO = (
    "Trino rounds the average of a decimal to the decimals of the column: 2.666 is 2.67. Cast the column to more decimals."
)
_UNNEST = "unnest as"
#: Not reserved everywhere, but alone they are a value, not a column.
_WITHOUT_PARENTHESES = frozenset({"current_catalog", "current_role", "current_schema", "system_user"})
#: Written only after `compile_check` accepted them.
_COMPILED_FIRST = (SUPPORT_SQLGLOT_FALLBACK, SUPPORT_HARDCODED, SUPPORT_REGISTERED)

#: Rendered in the source dialect and in each target that needs its own version.
Variants = dict[str, str]
CompileCheck = Callable[[list[Variants]], list[bool]]
#: Jinja calls -> the SQL each renders to on the target, None if it can't be used.
RenderCalls = Callable[[list[str]], list[str | None]]


class NotRepresentable(Exception):
    """This SQL can't be written as an argument of a dbt macro."""


@dataclass(frozen=True)
class Macro:
    """How a dbt macro does on the dialects of this run."""

    works: bool
    confidence: str
    #: Where what it renders is wrong, with the adapters installed here.
    broken: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Piece:
    """What stands behind a placeholder: SQL that is the same everywhere, or one
    version per dialect."""

    sql: str
    variants: Variants | None = None
    #: For a dbt macro: the call, with the author's own Jinja left as placeholders.
    call: str | None = None


@dataclass(frozen=True)
class _Found:
    start: int
    end: int
    kind: str
    advice: str
    support: str
    confidence: str
    piece: Piece | None
    #: The targets that need another version.
    dialects: tuple[str, ...] = ()
    evidence: dict[str, Verdict] = field(default_factory=dict)


#: The fields of a _Found after its position.
_Result = tuple[str, str, str, str, Piece | None, tuple[str, ...]]


def _depends_on_the_frame(fragment: str, text: str, end: int) -> bool:
    """`last_value(a) over (order by b)`. The first value is the same with both frames, unless NULLs are skipped."""
    call = fragment.lower()
    skips = call.startswith("first_value") and "ignore" in call
    if not skips and not call.startswith(("last_value", "nth_value")):
        return False
    over = _OVER.search(text, end)
    if over is None or not text[over.end() :].lstrip().startswith("("):
        return True  # a window with a name: written elsewhere
    first = text.index("(", over.end())
    depth, last = 0, len(text)
    for i in range(first, len(text)):
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        if depth == 0:
            last = i
            break
    window = text[first:last]
    return bool(_ORDERED.search(window)) and not _FRAME.search(window)


class SqlRewriter(Rule):
    def __init__(
        self,
        source: str,
        targets: Iterable[str],
        macro: Callable[[str], Macro],
        coexist: bool = True,
        compile_check: CompileCheck | None = None,
        strategies: Iterable[Strategy] = (),
        render_calls: RenderCalls | None = None,
        evidence: Evidence = bundled_evidence,
        types: dict[str, str] | None = None,
        model_types: Callable[[Path], dict[str, str] | None] = lambda path: None,
        only_executed: bool = True,
        queries: Callable[[str, str], Verdict | None] | None = None,
        rewrite_qualify: bool = False,
    ) -> None:
        #: What was executed for a whole query, from a source to a target: see qualify.py.
        self._queries = queries or (executed_everywhere if coexist else executed_queries)
        #: `coexist` only: it changes the SQL that the source runs. `migrate` always does.
        self._rewrite_qualify = rewrite_qualify or not coexist
        #: Report the functions that were never executed for this pair. Off to measure them.
        self._only_executed = only_executed
        #: Column -> `date`, `int64`...: see catalog.py.
        self._types = types or {}
        #: The same for one file, or None if its types weren't read: see warehouse_types.py.
        self._model_types = model_types
        self._own_types: dict[str, str] | None = None
        self._evidence = evidence
        self.source = source
        self.targets = [t for t in dict.fromkeys(targets) if t != source]
        self.coexist = coexist
        if not coexist and len(self.targets) > 1:
            raise ValueError("migrate rewrites for a single target dialect")
        self._macro = macro
        self._compile_check = compile_check
        self._strategies = tuple(strategies)
        self._compiled: dict[tuple[tuple[str, str], ...], bool] = {}
        # `coexist` needs the macros themselves: they are what works everywhere.
        self._render_calls = None if coexist else render_calls
        self._rendered: dict[str, str | None] = {}
        self._detectors = {t: SqlDetector(source, t) for t in self.targets}

    # -- Rule interface --------------------------------------------------------

    def reading(self, path: Path) -> None:
        self._own_types = self._model_types(path)

    def find(self, text: str) -> list[Match]:
        rendering = _Rendering(text, self)
        return [
            Match(
                line=text.count("\n", 0, f.start) + 1,
                snippet=text[f.start : f.end],
                macro=rendering.show(f.piece) if f.piece else rendering.restore(f.advice),
                kind=f.kind,
                support=f.support,
                confidence=f.confidence,
                start=f.start,
                end=f.end,
                dialects=f.dialects,
                evidence=f.evidence,
            )
            for f in self._scan(rendering)
        ]

    def fix(self, text: str) -> str:
        self._prepare([(text, self._own_types)])
        rendering = _Rendering(text, self)
        self._scan(rendering)
        return rendering.result()

    def expressions(self, text: str) -> int:
        """How many expressions of this file were looked at: the calls, casts, divisions, conditions and QUALIFY,
        and whatever else was reported. What needs nothing counts too, as in the cases of `conformance/`."""
        masked = MaskedSql(text)
        try:
            tokens = sqlglot.tokenize(masked.text, read=self.source)
        except SqlglotError:
            return len(self.find(text))
        calls = list(expression_spans(tokens, masked.text, self.source))
        windows = [(start, end) for start, end in window_spans(tokens, calls)]
        spans = [*calls, *division_spans(tokens, windows), *condition_spans(tokens, masked.text, self.source)]
        seen = {(masked.original_offset(s[0]), masked.original_offset(s[1] - 1) + 1) for s in spans}
        return len(seen | {(match.start, match.end) for match in self.find(text)})

    def prepare(self, texts: Iterable[str]) -> None:
        """Compile every sqlglot or registered translation these files need, all in one go.
        For `migrate`, also render every dbt macro on the target."""
        self._prepare([(text, None) for text in texts])

    def prepare_files(self, paths: Iterable[Path]) -> None:
        """The same, each file with its own types."""
        self._prepare([(path.read_text(encoding="utf-8"), self._model_types(path)) for path in paths])

    def _prepare(self, files: list[tuple[str, dict[str, str] | None]]) -> None:
        current = self._own_types
        pending: dict[tuple[tuple[str, str], ...], Variants] = {}
        for text, self._own_types in files:
            for found in self._scan(_Rendering(text, self)):
                if found.support in _COMPILED_FIRST and found.piece and found.piece.variants:
                    key = _key(found.piece.variants)
                    if key not in self._compiled:
                        pending[key] = found.piece.variants
        if pending and self._compile_check:
            self._compiled.update(zip(pending, self._compile_check(list(pending.values())), strict=True))
        render = self._render_calls
        # Only now: a translation just accepted can be the argument of a macro.
        found_pieces = []
        for text, self._own_types in files if render else ():
            found_pieces += [f.piece for f in self._scan(_Rendering(text, self)) if f.piece]
        self._own_types = current
        calls = list(dict.fromkeys(p.call for p in found_pieces if p.call and p.call not in self._rendered))
        if calls and render:
            self._rendered.update(zip(calls, render(calls), strict=True))

    def rendered(self, call: str | None) -> str | None:
        """The target's SQL for a macro call, or None to keep the macro."""
        sql = self._rendered.get(call) if call else None
        if sql is None or call is None or set(_PLACEHOLDER.findall(sql)) != set(_PLACEHOLDER.findall(call)):
            return None
        return sql

    def may_write(self, found: _Found) -> bool:
        if found.piece is None:
            return False
        if found.support not in _COMPILED_FIRST or found.piece.variants is None:
            return True
        return self._compiled.get(_key(found.piece.variants), False)

    def _compile_failed(self, piece: Piece | None) -> bool:
        return bool(piece and piece.variants) and self._compiled.get(_key(piece.variants)) is False  # type: ignore[union-attr, arg-type]

    # -- scanning --------------------------------------------------------------

    def _scan(self, rendering: _Rendering) -> list[_Found]:
        if not self.targets:
            return []
        text = rendering.masked.text
        try:
            tokens = sqlglot.tokenize(text, read=self.source)
        except SqlglotError:
            advice = "sqlglot could not read this file, check it by hand"
            return [_Found(0, 0, "file not checked", advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, tuple(self.targets))]

        guarded = target_guarded_spans(rendering.masked.original)
        for start, end in guarded:  # already dispatched: one opaque value for what encloses it
            rendering.add(rendering.masked.masked_offset(start), rendering.masked.masked_offset(end), None, None)
        found: list[_Found] = []

        def _register(
            start: int,
            end: int,
            result: _Result | None,
            verdicts: dict[str, Verdict] | None = None,
            shown: tuple[int, int] | None = None,
        ) -> None:
            """`shown`: what the report points at, when it isn't all that is written again."""
            first, last = shown or (start, end)
            original_start = rendering.masked.original_offset(first)
            original_end = rendering.masked.original_offset(last - 1) + 1
            item = _Found(original_start, original_end, *result) if result else None
            if item and item.support in _COMPILED_FIRST and self._compile_failed(item.piece):
                author = "sqlglot's" if item.support == SUPPORT_SQLGLOT_FALLBACK else "the registered"
                advice = f"{author} translation does not compile on every dialect, rewrite by hand"
                item = replace(item, advice=advice, support=SUPPORT_NO_MACRO, confidence=CONFIDENCE_SQLGLOT, piece=None)
            if item and inside_spans(original_start, guarded):
                item = None
            if item:
                executed = {t: v for t, v in (verdicts or {}).items() if t in item.dialects}
                found.append(replace(item, evidence=executed))
            rendering.add(start, end, item.piece if item and self.may_write(item) else None, item)

        for token in tokens:
            quoted = self._check_quotes(token, text, rendering)
            if quoted:
                _register(token.start, token.end + 1, quoted)
        for literal in old_dates(tokens) if "clickhouse" in self.targets and self.source != "clickhouse" else ():
            old = "date before 1970", "", SUPPORT_HARDCODED, CONFIDENCE_RUN, Piece(literal[2]), ("clickhouse",)
            _register(*literal[:2], old)
        named_later: dict[tuple[int, int], str] = {}
        if "clickhouse" in (self.source, *self.targets):
            read, unnamed = readings(tokens, text, self.source)
            if self.source != "clickhouse":
                for start, end in ranges_in_outer_joins(tokens, text, self.source):
                    refused = "outer join on a range", RANGE, SUPPORT_NO_MACRO, CONFIDENCE_RUN, None, ("clickhouse",)
                    _register(start, end, refused)
                named_later = dict.fromkeys(unnamed, SOURCE)
                named_later |= {(start, end): name for start, end, name in without_a_name(tokens, text)}
            for reading in read:
                _register(reading.start, reading.end, *self._check_reading(reading, text))
        today: dict[tuple[int, int], str] = {}
        for start, end in today_spans(tokens) if "clickhouse" in self.targets else ():
            _register(start, end, self._check_today(text[start:end]))
            today[start, end] = rendering.last_placeholder
        for token, word in star_spans(tokens):
            _register(token.start, token.end + 1, self._check_star(token.text, word))
        # Innermost first: what was already handled is a placeholder in the call
        # enclosing it, so each problem is reported once, where it is.
        calls = [c for c in expression_spans(tokens, text, self.source) if c[:2] not in today]
        windows = [(start, end, "") for start, end in window_spans(tokens, calls)]
        columns = [*division_spans(tokens, [w[:2] for w in windows]), *condition_spans(tokens, text, self.source)]
        types = self._own_types
        if types is None:
            types = {n: k for n, k in self._types.items() if n not in _aliases(tokens)}
        minus = list(minus_spans(tokens)) if self.source != "bigquery" else []
        if self.source != "bigquery":  # `select regexp_like(a, 'x')`: a condition, and a call
            tested = {c[:2] for c in columns if c[2] == CONDITION}
            called = {c[:2] for c in calls}
            if self.source == "clickhouse":  # 0 or 1: the column says more than the call
                calls = [c for c in calls if c[:2] not in tested]
            else:
                columns = [c for c in columns if c[:2] not in called]
            columns += interval_spans(tokens)
            columns += [(a, b, SUBTRACTION) for a, b in minus if self._between_dates(text[a:b], types)]
        spans = sorted([*calls, *windows, *columns], key=lambda s: s[1] - s[0])
        fused = _fused(spans, text, self.source, self.targets)
        orders = {(start, end): descending for start, end, descending in order_spans(tokens)}
        chained: set[tuple[int, int]] = set()
        if self.source != "bigquery":
            tests = (exp.Predicate, exp.Connector, exp.Not)  # only as a column: see condition_spans
            shapes = [
                (a, b, "")
                for a, b in [*shape_spans(tokens), *minus]
                if not isinstance(_unwrapped(text[a:b], self.source), tests)
            ]
            chained, read_with_them = self._chained([*spans, *shapes], text, types, orders, rendering)
            fused = (fused | read_with_them) - chained
            known = {s[:2] for s in spans if s[2]}
            spans = [s for s in spans if s[2] or s[:2] not in chained]
            spans += [(*s, "expression") for s in chained if s not in known]
            found += self._arrows(tokens, [*calls, *((*s, "") for s in chained)], rendering)
        after_in = {after.start for token, after in zip(tokens, tokens[1:], strict=False) if token.token_type is TokenType.IN}
        searched = {c[:2] for c in calls if self.source == "bigquery" and c[2].upper() == "UNNEST" and c[0] in after_in}
        named: dict[tuple[int, int], tuple[int, str]] = {}  # the calls to UNNEST -> the end of their alias, and its name
        for start, end, name in calls if self.source == "bigquery" else ():
            alias = _ALIAS.match(text, end)
            if name.upper() != "UNNEST" or (start, end) in searched or alias is None or _WITH_OFFSET.match(text, end):
                continue
            key = function_key(parse(text[start:end], self.source)) or ""
            native = any(v is not None and v.step == NATIVE for v in (self._evidence(t, key) for t in self.targets))
            if native and alias[1].lower() not in _RESERVED and "__jinja_" not in alias[1]:
                named[start, end] = alias.end(), alias[1]
        without = tuple(t for t in self.targets if t not in _HAS_QUALIFY)
        queries = (
            qualifies(
                tokens,
                text,
                self.source,
                without[0],
                rendering.masked.restore,
                _RESERVED | _WITHOUT_PARENTHESES,
                self._loses_quotes,
                (self.source, *self.targets) if self.coexist else (),
            )
            if without
            else []
        )
        subqueries = {(q.start, q.end): q for q in queries}
        spans += [(*span, _QUALIFY) for span in subqueries]
        spans += [(*span, _NAMED) for span in named_later]
        spans += [(start, end, _UNNEST) for (start, _), (end, _) in named.items()]
        spans = sorted([*spans, *((start, end, _ORDER) for start, end in orders)], key=lambda s: s[1] - s[0])
        kinds: dict[str, str] = types | dict.fromkeys(today.values(), "date")
        for start, end, name in spans:
            if (start, end) in fused:
                continue
            if not name:  # one value for the call around it, such as `round(sum(x) over (...), 2)`
                rendering.add(start, end, None, None)
                continue
            if name == _NAMED:
                piece = Piece(f"{rendering.fragment(start, end)} as {named_later[start, end]}")
                if named_later[start, end] == SOURCE:  # with the columns that need it
                    rendering.add(start, end, piece, None)
                else:
                    given = "column of a join without a name", "", SUPPORT_HARDCODED, CONFIDENCE_RUN, piece, ("clickhouse",)
                    _register(start, end, given)
                continue
            if name == _QUALIFY:
                query = subqueries[start, end]
                _register(start, end, *self._check_qualify(query, rendering, without), (query.clause, end))
                continue
            windowed = bool(_OVER.match(text, end))
            fragment = rendering.fragment(start, end)
            if name.upper() == "UNNEST" and self.source == "bigquery" and _WITH_OFFSET.match(text, end):
                advice = f"{', '.join(self.targets)} has no WITH OFFSET: number the rows with its own function, from 0"
                found_here = "UNNEST(...) WITH OFFSET", advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, tuple(self.targets)
                _register(start, end, found_here)
                continue
            if windowed and "snowflake" in (self.source, *self.targets) and _depends_on_the_frame(fragment, text, end):
                others = self.targets if self.source == "snowflake" else ("snowflake",)
                advice = "snowflake reads the whole group then, the others stop at the current row: write `rows between ...`"
                frame = f"{name.upper()}(...) without a frame", advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, tuple(others)
                _register(start, end, frame)
                continue
            if (start, end) in named:
                continue  # with its alias, a bit later
            if name == _UNNEST:
                call_end, item = next((b, item) for (a, b), (_, item) in named.items() if a == start)
                array = rendering.fragment(start, call_end)
                _register(start, end, self._check_from_unnest(array, item, text[call_end:end]))
                continue
            if (start, end) in searched:
                _register(start, end, self._check_in_list(fragment))
                continue
            if name == _ORDER:
                # The key itself may already be written in another way: with its table, or without its quotes.
                sorted_by = self._check_order(rendering.fragment(start, end, itself=True), orders[start, end])
                if sorted_by and sorted_by[4]:
                    rendering.cover(start, end)
                _register(start, end, sorted_by)
                continue
            if (start, end) in chained:
                result, verdicts = self._chain_result(fragment, name, kinds), None
            else:
                result = self._check_expression(fragment, name, rendering, windowed, text[start:end], types)
                verdicts = self._verdicts(fragment, windowed) if result else None
                if self.source == "bigquery" and name.upper() == "ROUND" and _rounds_a_division(text[start:end]):
                    result, verdicts = self._to_check(name, fragment, result, self._verdicts(fragment, windowed), HALFWAY)
                elif self.source == "clickhouse" and name.lower() in ("lag", "lead"):
                    seen = {t: v for t in self.targets if (v := self._evidence(t, f"{name.capitalize()} over"))}
                    result, verdicts = self._to_check(name, fragment, result, seen, NOT_NULLABLE)
            apart = tuple(t for t in self.targets if t != self.source and not {self.source, t} <= _EXACT_DECIMALS)
            if apart and _cuts_a_division(parse(text[start:end], self.source), types, self.source):
                # Every target of the rewrite stays listed, the notice is for those that divide otherwise.
                seen = {t: Verdict(UNCHANGED, CONFIDENCE_RUN) for t in (*(result[5] if result else ()), *apart)}
                result, verdicts = self._to_check(name, fragment, result, seen | (verdicts or {}), ON_THE_EDGE, only=apart)
            for engine, caveat, lost in (("clickhouse", TRUNCATED, exp.Div), ("trino", AVERAGE_ON_TRINO, exp.Avg)):
                apart = tuple(t for t in self.targets if t != self.source and engine in (self.source, t))
                if apart and _of_decimals(parse(text[start:end], self.source), lost, types):
                    seen = {t: Verdict(UNCHANGED, CONFIDENCE_RUN) for t in (*(result[5] if result else ()), *apart)}
                    result, verdicts = self._to_check(name, fragment, result, seen | (verdicts or {}), caveat, only=apart)
            _register(start, end, result, verdicts)
            if self.source != "bigquery" and (kind := kind_of(parse(text[start:end], self.source) or exp.Null(), types)):
                kinds[rendering.last_placeholder] = kind
        if self.source == "postgres":
            found += self._operators(tokens, text, rendering, found)
        return sorted(found, key=lambda f: (f.start, f.end))

    def _check_reading(self, name: Reading, text: str) -> tuple[_Result | None, dict[str, Verdict] | None]:
        """`select n + 1 as n, n * 10 as m`: see aliases.py."""
        others = tuple(t for t in self.targets if self.source == "clickhouse" or t == "clickhouse")
        kind = "alias named as a column"
        written = text[name.start : name.end]
        if name.unsure:
            said = {t: Verdict(UNCHANGED, CONFIDENCE_RUN, caveat=ALIAS_FIRST) for t in others}
            return (kind, "", SUPPORT_HARDCODED, CONFIDENCE_RUN, Piece(written), others), said
        if self.source != "clickhouse" and name.table is not None:
            return (kind, "", SUPPORT_HARDCODED, CONFIDENCE_RUN, Piece(f"{name.table}.{written}"), others), None
        advice = f"`{name.name}` is the alias on clickhouse, and the column on the others: write its table in front of it"
        return (kind, advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, others), None

    def _to_check(
        self,
        name: str,
        fragment: str,
        result: _Result | None,
        verdicts: dict[str, Verdict],
        caveat: str,
        only: tuple[str, ...] = (),
    ) -> tuple[_Result | None, dict[str, Verdict] | None]:
        """What was executed is right, but `caveat` says what depends on the types: `round(a / b, 2)`."""
        if result and result[4] is None:  # by hand already
            return result, verdicts
        verdicts = {
            t: replace(v, caveat=f"{v.caveat} {caveat}".strip()) if not only or t in only else v
            for t, v in verdicts.items()
        }
        if not verdicts:
            return result, None
        confidence = _weakest(v.confidence for v in verdicts.values())
        # The report lists every target, even those that keep the text as it is.
        kind, advice, support, tier, piece, _ = result or (
            f"{name.upper()}(...)",
            "",
            SUPPORT_HARDCODED,
            confidence,
            Piece(fragment),
            (),
        )
        return (kind, advice, support, tier, piece, tuple(verdicts)), verdicts

    def _check_qualify(
        self, query: Qualify, rendering: _Rendering, without: tuple[str, ...]
    ) -> tuple[_Result, dict[str, Verdict] | None]:
        # With `coexist`, the source and the targets that have QUALIFY run the new text too.
        dialects = (self.source, *self.targets) if self.coexist else without
        verdicts = {d: replace(v, caveat=query.caveat) for d in dialects if (v := self._queries(self.source, d))}
        missing = [d for d in dialects if d not in verdicts]
        advice = query.advice or "filter on the window function in an outer SELECT"
        if missing and not query.advice:
            advice = f"never executed on {', '.join(missing)} from {self.source}: {advice}"
        elif not query.advice and not self._rewrite_qualify:
            advice += ". `coexist --rewrite-qualify` writes it, on the source too, and so does `migrate`"
        if missing or query.advice or not self._rewrite_qualify:
            advice = f"{', '.join(without)} has no QUALIFY: {advice}"
            return ("QUALIFY", advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, without), None
        piece = Piece(query.write(rendering.fragment))
        confidence = _weakest(v.confidence for v in verdicts.values())
        return ("QUALIFY", "", SUPPORT_HARDCODED, confidence, piece, without), verdicts

    def _between_dates(self, sql: str, types: dict[str, str]) -> bool:
        """Whether `a - b` may be a number of days: Trino and BigQuery give an interval."""
        node = parse(sql, self.source)
        if not isinstance(node, exp.Sub):
            return False
        kinds = {kind_of(node.this, types), kind_of(node.expression, types)}
        columns = isinstance(node.this, exp.Column) and isinstance(node.expression, exp.Column)
        return kinds == {"date"} or (
            kinds == {None} and columns and not {"trino", "bigquery"}.isdisjoint((self.source, *self.targets))
        )

    def _chained(
        self,
        spans: list[tuple[int, int, str]],
        text: str,
        types: dict[str, str],
        orders: dict[tuple[int, int], bool],
        rendering: _Rendering,
    ) -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
        """The spans that are the SQL of a case, proven on every target, and those read with them."""
        chained: set[tuple[int, int]] = set()
        inside: set[tuple[int, int]] = set()
        for start, end in sorted({s[:2] for s in spans}, key=lambda s: s[0] - s[1]):
            fragment = text[start:end]
            if (start, end) in inside or _OVER.match(text, end) or rendering.has_control_block(fragment):
                continue
            if any(start <= a and b <= end and self._moves_nulls(descending) for (a, b), descending in orders.items()):
                continue
            node = parse(fragment, self.source)
            if node is None or not all(chain(node, self.source, t, types) for t in self.targets):
                continue
            chained.add((start, end))
            links = [link for t in self.targets if (link := chain(node, self.source, t, types))]
            arguments = [value for link in links for value in link.arguments]
            for a, b, _ in spans:
                if start <= a and b <= end and (a, b) != (start, end):
                    inner = parse(text[a:b], self.source)
                    if inner is None or not any(inner == part for value in arguments for part in value.walk()):
                        inside.add((a, b))
        return chained, inside

    def _chain_result(self, fragment: str, name: str, types: dict[str, str]) -> _Result | None:
        node = parse(fragment, self.source)
        links: dict[str, Link] = {t: link for t in self.targets if (link := chain(node, self.source, t, types))}
        changed = {t: link for t, link in links.items() if _squeezed(link.sql) != _squeezed(fragment)}
        kind = f"{name.upper()}(...)"
        if len(links) < len(self.targets):
            advice = "the type of an argument decides: check it by hand"
            return kind, advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, tuple(self.targets)
        if not changed:
            return None
        variants = {self.source: fragment, **{t: _enclosed(link.sql, parse(link.sql, t), t) for t, link in changed.items()}}
        tier = _weakest(link.confidence for link in changed.values())
        return kind, "", SUPPORT_HARDCODED, tier, Piece(fragment, variants), tuple(changed)

    def _moves_nulls(self, descending: bool) -> bool:
        """Whether an `order by` that doesn't say where NULLs go puts them elsewhere on a target."""
        return any(_nulls_first(t, descending) != _nulls_first(self.source, descending) for t in self.targets)

    def _check_order(self, fragment: str, descending: bool) -> _Result | None:
        first = _nulls_first(self.source, descending)
        others = tuple(t for t in self.targets if _nulls_first(t, descending) != first)
        verdicts = {t: v for t in others if (v := self._evidence(t, NULLS_ORDER))}
        if first is None or not others:
            return None
        kind, written = "order by", f"{fragment} nulls {'first' if first else 'last'}"
        if self.targets == ["bigquery"] and not fragment.split()[0].isdigit():
            # BigQuery refuses NULLS LAST in a window that sums and in an aggregate: a first key says it everywhere.
            key = _DIRECTION.sub("", fragment)
            written = f"{key} is null{' desc' if first else ''}, {fragment}"
            return kind, "", SUPPORT_HARDCODED, CONFIDENCE_RUN, Piece(written), others
        if any(t not in verdicts or verdicts[t].step != NATIVE for t in others):
            return kind, f"NULLs are not at the same end: {written}", SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, others
        # Every dialect reads it: one version for all.
        return kind, "", SUPPORT_HARDCODED, _weakest(v.confidence for v in verdicts.values()), Piece(written), others

    def _arrows(self, tokens: list[Token], calls: list[tuple[int, int, str]], rendering: _Rendering) -> list[_Found]:
        """`j -> '$.a'`: an operator, so no call to check. Inside a call, it is checked with it."""
        targets = tuple(self.targets)
        advice = f"{', '.join(targets)} doesn't read JSON with this operator as {self.source} does: use its JSON function"
        found = []
        for token in tokens:
            inside = any(start < token.start < end for start, end, _ in calls)
            if targets and token.token_type in (TokenType.ARROW, TokenType.DARROW) and not inside:
                start, end = (rendering.masked.original_offset(offset) for offset in (token.start, token.end))
                kind = f"a {token.text} b"
                found.append(_Found(start, end + 1, kind, advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, targets))
        return found

    def _operators(self, tokens: list[Token], text: str, rendering: _Rendering, found: list[_Found]) -> list[_Found]:
        """An operator is no call: without this, one the target can't run is left as written, and not said."""
        reported = []
        pieces = [(token.start, token.end + 1) for token in tokens if token.token_type is not TokenType.STRING]
        for i, (start, end) in enumerate(pieces):
            # `!~`, `<<` and `>>` are two tokens.
            after = pieces[i + 1] if i + 1 < len(pieces) and pieces[i + 1][0] == end else None
            if after and (text[start:end] == "!" or text[start:end] in "<>" and text[slice(*after)] == text[start:end]):
                end = after[1]
            operator = text[start:end]
            targets = tuple(t for t in self.targets if operator not in _RUNS_ALIKE.get(t, frozenset()))
            if operator not in _POSTGRES_OPERATORS or not targets:
                continue
            first = rendering.masked.original_offset(start)
            last = rendering.masked.original_offset(end - 1) + 1
            holding = [f for f in found if f.start <= first and last <= f.end]
            if any("manual" in f.support for f in holding) or any(self._writes_without(f, operator, targets) for f in holding):
                continue  # said, or written again in another way
            advice = f"{', '.join(targets)} doesn't run `{operator}` as postgres does: use its function"
            reported.append(_Found(first, last, f"a {operator} b", advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, targets))
        return reported

    def _writes_without(self, found: _Found, operator: str, targets: tuple[str, ...]) -> bool:
        """Whether what is written for each of `targets` no longer has the operator."""
        variants = found.piece.variants if found.piece else None
        if not variants or operator not in variants.get(self.source, ""):
            return False
        forms = _STILL_THERE.get(operator, (operator,))
        return all(t in variants and not any(form in variants[t] for form in forms) for t in targets)

    def _check_today(self, written: str) -> _Result | None:
        """ClickHouse takes `current_date` for a column."""
        others = tuple(t for t in self.targets if t == "clickhouse" and not written.endswith(")"))
        if not others:
            return None
        piece = Piece(written, {self.source: written, "clickhouse": f"{written}()"})
        return "current_date", "", SUPPORT_HARDCODED, CONFIDENCE_RUN, piece, others

    def _check_star(self, written: str, word: str) -> _Result | None:
        if self.source != "bigquery":
            return None
        kind = f"* {word} (...)"
        without = tuple(t for t in self.targets if t not in _STAR_EXCEPT)
        if without:
            advice = f"{', '.join(without)} can't leave out or replace a column of `*`: list the columns"
            return kind, advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, without
        others = {t: _STAR_EXCEPT[t] for t in self.targets if word == "EXCEPT" and _STAR_EXCEPT[t] != "except"}
        if not others:
            return None
        piece = Piece(written, {self.source: written, **others})
        return kind, "", SUPPORT_SQLGLOT_FALLBACK, CONFIDENCE_SQLGLOT, piece, tuple(others)

    def _check_quotes(
        self, token: Token, text: str, rendering: _Rendering
    ) -> _Result | None:
        quote = text[token.start]
        foreign_names = tuple(t for t, d in self._detectors.items() if quote in d.foreign_identifier_quotes)
        foreign_strings = tuple(t for t, d in self._detectors.items() if quote in d.foreign_string_quotes)
        if token.token_type is TokenType.IDENTIFIER and foreign_names:
            kind = f"{quote}identifier{quote}"
            if self._needs_no_quotes(token.text):
                return kind, "", SUPPORT_NATIVE, CONFIDENCE_SQLGLOT, Piece(token.text), foreign_names
            if "." in token.text or "__jinja_" in token.text:
                advice = "quote each part of the name on its own with adapter.quote()"
                return kind, advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, foreign_names
            if "snowflake" in self.targets and token.text != token.text.upper():
                # Unquoted names are stored in upper case there, so quoting `txt`
                # would look for a column that doesn't exist.
                advice = "quoting makes this name case-sensitive on snowflake, rename it or quote it by hand"
                return kind, advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, foreign_names
            call = f"adapter.quote({_jinja_string(token.text)})"
            piece = Piece(rendering.masked.stash("{{ " + call + " }}"), call=call)
            return kind, "", SUPPORT_NATIVE, CONFIDENCE_SQLGLOT, piece, foreign_names
        if token.token_type is TokenType.STRING and foreign_strings:
            kind = f"string literal in {quote}"
            if "'" not in token.text and "\\" not in token.text:
                return kind, "", SUPPORT_NATIVE, CONFIDENCE_SQLGLOT, Piece(f"'{token.text}'"), foreign_strings
            if "__jinja_" in token.text:
                return kind, "use single quotes", SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, foreign_strings
            escaped = rendering.masked.stash("{{ dbt.escape_single_quotes(" + _jinja_string(token.text) + ") }}")
            macro = self._macro("escape_single_quotes")
            return kind, "", SUPPORT_NATIVE, macro.confidence, Piece(f"'{escaped}'"), foreign_strings
        return None

    def _loses_quotes(self, name: str) -> bool:
        """What `_check_quotes` does with a name that the source writes in quotes."""
        quote = exp.to_identifier(name, quoted=True).sql(self.source)[0]
        return self._needs_no_quotes(name) and any(quote in d.foreign_identifier_quotes for d in self._detectors.values())

    def _needs_no_quotes(self, name: str) -> bool:
        """Whether `name` is the same column without quotes. Not from a dialect where
        quotes decide of the case."""
        return (
            self.source in ("bigquery", "duckdb")
            and bool(_PLAIN_NAME.fullmatch(name))
            and "__jinja_" not in name
            and name.lower() not in _RESERVED
            and all(sqlglot.tokenize(name, read=d)[0].token_type is TokenType.VAR for d in (self.source, *self.targets))
        )

    def _advice(self, problem: Problem, target: str, windowed: bool) -> str:
        """`migrate` leaves dbt macros behind, so it doesn't suggest any."""
        if self.coexist:
            return problem.advice(target)
        return self._by_hand(problem, target, windowed) or proposal(problem.node, target)

    def _by_hand(self, problem: Problem, target: str, windowed: bool) -> str | None:
        # The rules compare with BigQuery only.
        return dialect_sql(problem.node, target, windowed) if problem.node and self.source == "bigquery" else None

    def _check_expression(
        self,
        fragment: str,
        name: str,
        rendering: _Rendering,
        windowed: bool = False,
        whole: str = "",
        types: dict[str, str] | None = None,
    ) -> _Result | None:
        typed_null = _TYPED_NULL.fullmatch(fragment)
        if typed_null and _DBT_TYPE.fullmatch(rendering.restore(typed_null[1] or typed_null[2])):
            return self._check_typed_null(fragment, name, typed_null[1] or typed_null[2])
        written = _CAST_TYPE.search(fragment) if name.lower() in ("::", "cast", "safe_cast", "try_cast") else None
        if written and _DBT_FLOAT.fullmatch(rendering.restore(written[1] or written[2])):
            resized = tuple(t for t in self.targets if (t in _SHORT_FLOAT) != (self.source in _SHORT_FLOAT))
            if resized:
                sizes = "4 bytes on {}, 8 on {}" if self.source in _SHORT_FLOAT else "8 bytes on {}, 4 bytes on {}"
                sizes = sizes.format(self.source, ", ".join(resized))
                advice = f"dbt.type_float() has {sizes}: the value may change, check it by hand"
                return "cast to dbt.type_float()", advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, resized
        verdicts = self._verdicts(fragment, windowed)
        unproven = self._unproven(fragment, name, verdicts)
        problems: dict[str, Problem] = {}
        differences: dict[str, Difference] = {}
        silent = set()  # reads the same there, and nobody saw its value
        for t, detector in self._detectors.items():
            if self.source != "bigquery":
                other = difference(fragment, name, self.source, t, windowed, self._evidence, whole, types)
                operator = name in (DIVISION, SUBTRACTION, INTERVAL, CONDITION)  # reads the same everywhere
                if other is None and not operator and self._only_executed:
                    other = never_executed(parse(whole or fragment, self.source), self.source, t, self._evidence)
                if other and (other.sql or "").upper() != fragment.upper():
                    problems[t], differences[t] = detector.problem(fragment, name), other
                elif not other and not operator and (unread := detector.check(fragment, name)):
                    problems[t] = unread
                continue
            verdict = verdicts.get(t)
            if verdict and verdict.step == UNCHANGED:
                continue
            if name in (DIVISION, CONDITION):
                # Reads the same everywhere: a problem only where it was seen to differ.
                p = detector.problem(fragment, name)
                if p.node is None:  # a division of something that can't be read
                    division = self._evidence(t, function_key(parse("a / b", "bigquery")) or "")
                    differs = bool(division and division.step != UNCHANGED)
                else:
                    # `a / 2.0` needs nothing: its translation is the same.
                    same = name == DIVISION and p.translated == generate(p.node, self.source)
                    differs = bool(verdict and (name == DIVISION or not verdict.portable)) and not same
                if differs:
                    problems[t] = p
                continue
            # Reads the same everywhere, but was seen to return another value.
            found = detector.check(fragment, name)
            if found is None and verdict and (verdict.step is None or not verdict.portable):  # or nothing was right
                found = detector.problem(fragment, name)
            if found is None and t in unproven:
                found = detector.problem(fragment, name)
                silent.add(t)
            if found:
                problems[t] = found
        if not problems:
            return None
        target, problem = next(iter(problems.items()))
        writable = not rendering.has_control_block(fragment)
        for t, d in differences.items():
            if d.sql is None or not writable:
                advice = f"{t} is known to return another value here, or the type of a column decides: check it by hand"
                advice = d.reason or advice
                if not d.reason and problems[t].node is not None and problems[t].translated is None:
                    advice = NO_EQUIVALENT
                return problems[t].kind, advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, tuple(problems)

        # 1. dbt macro
        manual = False
        macro_fits = all(v is None or v.step == MACRO for v in map(verdicts.get, problems))
        if problem.macro and problem.node is not None and not macro_fits:
            manual = True
        elif problem.macro and problem.node is not None and not differences and not unproven & problems.keys():
            call = self._macro_call(problem.node, rendering) if writable else None
            macro = self._macro(call[0]) if call else None
            executed = all(verdicts.get(t) for t in problems)  # says more than having compiled
            # Another adapter version may have been executed: a safe_cast that is a cast here is one.
            cast_here = call and call[0] == "safe_cast" and macro and macro.broken & set(self.targets)
            if call and macro and (macro.works or (executed and not cast_here)):
                template = self._macro_call(problem.node, rendering, keep_placeholders=True)
                piece = Piece(rendering.masked.stash("{{ " + call[1] + " }}"), call=template[1] if template else None)
                tiers = [v.confidence if (v := verdicts.get(t)) else macro.confidence for t in problems]
                return problem.kind, "", SUPPORT_NATIVE, _weakest(tiers), piece, tuple(problems)
            if problem.macro not in ("cast", "safe_cast"):
                manual = True

        # 2. sqlglot, 3. hand-written, 4. registered: every target that needs a rewrite
        # must get one. With a macro a human has to apply, only what was executed or
        # the project registered may replace it.
        variants: Variants = {self.source: fragment}
        supports, tiers_used = set(), set()
        for t, p in problems.items():
            version: tuple[str, str, str] | None
            verdict = verdicts.get(t)
            if t in differences:  # proven on both sides, but the two were not executed together
                sql = differences[t].sql or ""
                version = _enclosed(sql, parse(sql, t), t), SUPPORT_HARDCODED, CONFIDENCE_SQLGLOT
            elif t in unproven:
                version = self._registered(p, t) if writable else None
                if version is None:
                    return self._never_executed(p, t, windowed, t in silent, tuple(problems))
            elif writable and verdict and verdict.step == MACRO:
                version = self._macro_version(p, t, rendering, verdict)
            else:
                version = self._version(p, t, manual, windowed, verdict) if writable else None
            if version is None:
                if manual and problem.macro:
                    tier = self._macro(problem.macro).confidence
                    return problem.kind, self._advice(p, t, windowed), SUPPORT_MANUAL, tier, None, tuple(problems)
                advice = self._advice(p, t, windowed)
                if isinstance(p.node, exp.TryCast):
                    advice = f"{t} has no cast that returns NULL on failure, rewrite by hand"
                return problem.kind, advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, tuple(problems)
            variants[t], support, tier = version
            supports.add(support)
            tiers_used.add(tier)
        order = (SUPPORT_REGISTERED, SUPPORT_HARDCODED, SUPPORT_SQLGLOT_FALLBACK, SUPPORT_NATIVE)
        support = next(s for s in order if s in supports)
        return problem.kind, "", support, _weakest(tiers_used), Piece(fragment, variants), tuple(problems)

    def _check_typed_null(self, fragment: str, name: str, dbt_type: str) -> _Result | None:
        """dbt writes the type of each dialect, and NULL is NULL whatever the type. Not a column:
        FLOAT has 4 bytes or 8."""
        others = {t: f"CAST(NULL AS {dbt_type})" for t in self.targets if name == "::" and t not in DOUBLE_COLON_DIALECTS}
        if "clickhouse" in self.targets:  # an error there when the type isn't Nullable
            others["clickhouse"] = f"CAST(NULL AS Nullable({dbt_type}))"
        if not others:
            return None
        tier = CONFIDENCE_RUN if set(others) == {"clickhouse"} else CONFIDENCE_SQLGLOT
        piece = Piece(fragment, {self.source: fragment, **others})
        return "NULL with a type from dbt", "", SUPPORT_HARDCODED, tier, piece, tuple(others)

    def _verdicts(self, fragment: str, windowed: bool) -> dict[str, Verdict]:
        """What was executed for this function, for each target that has evidence."""
        key = function_key(parse(fragment, self.source), windowed, fragment) if self.source == "bigquery" else None
        return {t: v for t in self.targets if (v := self._evidence(t, key))} if key else {}

    def _unproven(self, fragment: str, name: str, verdicts: dict[str, Verdict]) -> frozenset[str]:
        """The targets where BigQuery's functions were measured, but not this one."""
        node = parse(fragment, self.source)
        if self.source != "bigquery" or not self._only_executed or name in (DIVISION, CONDITION) or node is None:
            return frozenset()
        if not can_be_executed(node) or (isinstance(node, exp.Cast) and "__jinja_" in node.to.sql(self.source)):
            return frozenset()  # `cast(a as {{ dbt.type_string() }})`: dbt gives the type
        return frozenset(t for t in self.targets if measured(t) and t not in verdicts)

    def _never_executed(self, p: Problem, target: str, windowed: bool, silent: bool, targets: tuple[str, ...]) -> _Result:
        advice = self._advice(p, target, windowed)
        if self.coexist and p.macro and not isinstance(p.node, exp.Cast) and not silent:
            return p.kind, advice, SUPPORT_MANUAL, self._macro(p.macro).confidence, None, targets
        if isinstance(p.node, exp.TryCast) and target in ("clickhouse", "postgres"):
            advice = f"{target} has no cast that returns NULL on failure, rewrite by hand"
        elif silent:
            advice = "check the value by hand"
        elif advice == NO_EQUIVALENT or (p.node and p.node.find(exp.Anonymous)):
            return p.kind, advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, targets  # it says enough
        advice = f"never executed from {self.source} to {target}: {advice}"
        return p.kind, advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, targets

    def _check_in_list(self, fragment: str) -> _Result:
        """`a in unnest([1, 2])`, which BigQuery alone reads: `a in (1, 2)`."""
        kind, targets = "IN UNNEST(...)", tuple(self.targets)
        key = function_key(parse(f"a in {fragment}", self.source)) or ""
        verdicts = [self._evidence(t, key) for t in targets]
        if key.endswith("list") and all(v and v.step == NATIVE for v in verdicts):
            written = f"({fragment[fragment.index('[') + 1 : fragment.rindex(']')].strip()})"
            return kind, "", SUPPORT_HARDCODED, _weakest(v.confidence for v in verdicts if v), Piece(written), targets
        advice = f"{', '.join(targets)} can't search an array this way: write a list, or join on its values"
        return kind, advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, targets

    def _check_from_unnest(self, fragment: str, alias: str, tail: str) -> _Result | None:
        """`unnest([1, 2]) as a`: `a` is a column on BigQuery, DuckDB and Postgres, a table on the others."""
        kind, node = "UNNEST(...)", parse(fragment, self.source)
        variants: Variants = {self.source: fragment + tail}
        tiers = []
        for t in self.targets:
            verdict = self._evidence(t, function_key(node) or "")
            sql = None
            if node is not None and verdict and verdict.step == UNCHANGED:
                continue
            if node is not None and verdict and verdict.step == NATIVE:
                sql = from_unnest(node, alias, t)
            elif node is not None and verdict and verdict.step:
                translated = generate(node, t)
                sql = translated + tail if translated else None
            if sql is None or verdict is None:
                advice = f"{t} reads the items of an array in another way: join on them by hand"
                return kind, advice, SUPPORT_NO_MACRO, CONFIDENCE_SQLGLOT, None, tuple(self.targets)
            variants[t] = sql
            tiers.append(verdict.confidence)
        if not tiers:
            return None
        others = tuple(t for t in self.targets if t in variants)
        return kind, "", SUPPORT_HARDCODED, _weakest(tiers), Piece(fragment + tail, variants), others

    def _macro_version(
        self, problem: Problem, target: str, rendering: _Rendering, verdict: Verdict
    ) -> tuple[str, str, str] | None:
        """For a target where the macro was right, when another one needs something else: the
        macro in its own branch."""
        if problem.node is None:
            return None
        call = self._macro_call(problem.node, rendering, only=target)
        if call and (call[0] != "safe_cast" or target not in self._macro(call[0]).broken):
            return rendering.masked.stash("{{ " + call[1] + " }}"), SUPPORT_NATIVE, verdict.confidence
        translated = self._trusted_translation(problem, target)
        if translated is None or problem.macro not in (None, "cast", "safe_cast"):
            return None
        return translated, SUPPORT_SQLGLOT_FALLBACK, verdict.confidence

    def _version(
        self, problem: Problem, target: str, manual: bool, windowed: bool, verdict: Verdict | None
    ) -> tuple[str, str, str] | None:
        """(SQL for `target`, support, confidence): from the step that was executed, else from
        the first one that has something."""
        translated = self._trusted_translation(problem, target)
        by_hand = self._by_hand(problem, target, windowed)
        if verdict and verdict.step == SQLGLOT:
            executed = translated or _any_translation(problem, target)
            return (executed, SUPPORT_SQLGLOT_FALLBACK, verdict.confidence) if executed else None
        if verdict and verdict.step == NATIVE:
            return (by_hand, SUPPORT_HARDCODED, verdict.confidence) if by_hand else None
        if verdict and verdict.step is None:
            manual = True  # every one returned another value
        # `by_hand` without evidence: sqlglot's own version is known to differ, a human decides.
        if not manual and by_hand is None and translated is not None:
            return translated, SUPPORT_SQLGLOT_FALLBACK, CONFIDENCE_SQLGLOT
        return self._registered(problem, target)

    def _registered(self, problem: Problem, target: str) -> tuple[str, str, str] | None:
        """What a strategy of the project writes: whoever registered it answers for it."""
        if problem.node is None:
            return None
        for strategy in self._strategies:
            result = strategy.rewrite(problem.node, target)
            if result is not None:
                sql, confidence = result
                return _enclosed(sql, parse(sql, target), target), SUPPORT_REGISTERED, confidence
        return None

    @staticmethod
    def _trusted_translation(problem: Problem, target: str) -> str | None:
        node, translated = problem.node, problem.translated
        if node is None or translated is None or node.find(exp.Anonymous, exp.Dot):
            return None
        # A format held in a column or in Jinja can't be translated.
        if any(isinstance(n.args.get("format"), exp.Expr) and not n.args["format"].is_string for n in node.walk()):
            return None
        back = parse(translated, target)
        if back is None or back.find(exp.Anonymous) or generate(back, target) != translated:
            return None
        if isinstance(node, exp.TryCast) and not isinstance(back, exp.TryCast):
            return None
        return _enclosed(translated, back, target)

    # -- dbt macros ------------------------------------------------------------

    def _macro_call(
        self, node: exp.Expr, rendering: _Rendering, keep_placeholders: bool = False, only: str | None = None
    ) -> tuple[str, str] | None:
        """(macro name, Jinja call) for the macros whose arguments map one to one.
        The others are left to a human: a swapped argument breaks data, not the build.
        `only`: it is written in the branch of this target alone."""

        def _arg(arg: exp.Expr) -> str:
            return rendering.as_jinja(arg.sql(self.source), keep_placeholders)

        try:
            if isinstance(node, exp.Cast):
                abstract = None if node.to.expressions else _ABSTRACT_TYPES.get(node.to.this)
                if abstract is None or node.args.get("format"):
                    return None
                if abstract == "float64":
                    dialects = [only] if only else [self.source, *self.targets]
                    # On BigQuery itself, a FLOAT64 has no reason to become a NUMERIC.
                    on_source = self.coexist and self.source == "bigquery" and not only
                    if on_source or not DECIMAL_KEEPS_FRACTION.issuperset(dialects):
                        return None
                macro = "safe_cast" if isinstance(node, exp.TryCast) else "cast"
                return macro, f"dbt.{macro}({_arg(node.this)}, {CAST_TYPE_CANDIDATES[abstract]})"
            if isinstance(node, exp.Concat):
                return "concat", f"dbt.concat([{', '.join(_arg(e) for e in node.expressions)}])"
            unit = node.args.get("unit")
            if not isinstance(unit, exp.Var):
                return None
            part = _jinja_string(unit.name.lower())
            whole_units = isinstance(node, exp.TimestampDiff) and self.source == "bigquery"  # see dialects/
            if isinstance(node, (exp.DateDiff, exp.DatetimeDiff, exp.TimestampDiff)) and not whole_units:
                # sqlglot's node is `this - expression`, dbt's macro is (from, to).
                return "datediff", f"dbt.datediff({_arg(node.expression)}, {_arg(node.this)}, {part})"
            if isinstance(node, (exp.DateAdd, exp.DateSub)):
                interval = _interval(node.expression, negate=isinstance(node, exp.DateSub))
                if interval is None:
                    return None
                return "dateadd", f"dbt.dateadd({part}, {interval}, {_arg(node.this)})"
        except NotRepresentable:
            pass
        return None


def _nulls_first(dialect: str, descending: bool) -> bool | None:
    where = _NULLS.get(dialect)
    return None if where is None else where == ("largest" if descending else "smallest")


def _aliases(tokens: list[Token]) -> set[str]:
    """Names given again in this file: the catalog may not speak of them."""
    return {after.text.lower() for token, after in zip(tokens, tokens[1:], strict=False) if token.token_type is TokenType.ALIAS}


def _unwrapped(sql: str, dialect: str) -> exp.Expr | None:
    node = parse(sql, dialect)
    return node.unnest() if isinstance(node, exp.Paren) else node


def _squeezed(sql: str) -> str:
    return "".join(sql.split()).upper()


class _Rendering:
    """The pieces of one file, and how to put it back together."""

    def __init__(self, text: str, rewriter: SqlRewriter) -> None:
        self.masked = MaskedSql(text)
        self._rewriter = rewriter
        self._pieces: dict[str, Piece] = {}
        self._spans: list[tuple[int, int, str]] = []
        self.last_placeholder = ""

    def add(self, start: int, end: int, piece: Piece | None, item: _Found | None) -> None:
        fragment = self.fragment(start, end)
        placeholder = self.masked.stash(self.masked.restore(fragment))
        self._pieces[placeholder] = piece or Piece(fragment)
        self._spans.append((start, end, placeholder))
        self.last_placeholder = placeholder

    def fragment(self, start: int, end: int, itself: bool = False) -> str:
        """`text[start:end]` with what was already handled replaced by placeholders. With `itself`, also when
        that is all of it: a SELECT can be the whole file."""
        inner = [s for s in self._spans if start <= s[0] and s[1] <= end and (itself or (s[0], s[1]) != (start, end))]
        parts, cursor = [], start
        # Outermost first at each position; whatever it covers is skipped.
        for inner_start, inner_end, placeholder in sorted(inner, key=lambda s: (s[0], -s[1])):
            if inner_start < cursor:
                continue
            parts += [self.masked.text[cursor:inner_start], placeholder]
            cursor = inner_end
        return "".join([*parts, self.masked.text[cursor:end]])

    def cover(self, start: int, end: int) -> None:
        """What was written for exactly this text is now a part of what comes next."""
        self._spans = [s for s in self._spans if s[:2] != (start, end)]

    def result(self) -> str:
        text = self.fragment(0, len(self.masked.text), itself=True)
        dialect = None if self._rewriter.coexist else self._rewriter.targets[0] if self._rewriter.targets else None
        return self.masked.restore_comments(self.as_sql(text, dialect))

    def show(self, piece: Piece) -> str:
        """What will be written, for the report."""
        sql = self._piece_sql(piece, None if self._rewriter.coexist else self._rewriter.targets[0])
        return self.masked.restore_comments(sql)

    def restore(self, sql: str) -> str:
        return self.masked.restore(sql)

    def has_control_block(self, sql: str) -> bool:
        return "{%" in self.masked.restore(sql)

    def as_sql(self, sql: str, dialect: str | None) -> str:
        """SQL text. With a dialect, only that dialect's version of each piece."""
        return _PLACEHOLDER.sub(lambda m: self._placeholder_sql(m.group(0), dialect), sql)

    def _placeholder_sql(self, placeholder: str, dialect: str | None) -> str:
        piece = self._pieces.get(placeholder)
        return self._piece_sql(piece, dialect) if piece else self.masked.restore(placeholder)

    def _piece_sql(self, piece: Piece, dialect: str | None) -> str:
        if piece.variants is None:
            rendered = self._rewriter.rendered(piece.call)
            return self.masked.restore(rendered) if rendered is not None else self.as_sql(piece.sql, dialect)
        source = self._rewriter.source
        if dialect is not None:
            return self.as_sql(piece.variants.get(dialect, piece.variants[source]), dialect)
        written = {d: self.as_sql(piece.variants.get(d, piece.variants[source]), d) for d in (source, *self._rewriter.targets)}
        # Targets that read the original as is stay on the source's branch, unless something
        # inside is written differently for them.
        unchanged = [d for d, sql in written.items() if sql == written[source]]
        rest = [d for d in written if d not in unchanged]
        if not rest:
            return written[source]
        *others, last = rest
        sql = "{% if " + _is_target(unchanged) + " %}" + written[source]
        for d in others:
            sql += "{% elif " + _is_target([d]) + " %}" + written[d]
        return sql + "{% else %}" + written[last] + "{% endif %}"

    def as_jinja(self, sql: str, keep_placeholders: bool = False) -> str:
        """The same SQL as a Jinja expression, to pass to a dbt macro. With
        `keep_placeholders`, the author's own Jinja stays a placeholder, in the text."""
        parts = self._jinja_parts(sql, keep_placeholders)
        if len(parts) == 1:
            return parts[0][1]
        return " ~ ".join(code if is_text or code.isidentifier() else f"({code})" for is_text, code in parts)

    def _jinja_parts(self, sql: str, keep_placeholders: bool) -> list[tuple[bool, str]]:
        parts: list[tuple[bool, str]] = []
        text = ""
        for chunk in self._flatten(sql, keep_placeholders):
            if isinstance(chunk, str):
                text += chunk
                continue
            if text:
                parts.append((True, _jinja_string(text)))
                text = ""
            parts.append((False, chunk.sql))
        if text or not parts:
            parts.append((True, _jinja_string(text)))
        return parts

    def _flatten(self, sql: str, keep_placeholders: bool) -> list[str | Piece]:
        """Plain SQL chunks and, as Pieces, bare Jinja expressions."""
        chunks: list[str | Piece] = []
        for part in _PLACEHOLDER.split(self.masked.drop_comments(sql)):
            piece = self._pieces.get(part)
            if not _PLACEHOLDER.fullmatch(part):
                chunks.append(part)
            elif piece is None:
                raw = self.masked.restore(part)
                if not raw.startswith("{{"):
                    raise NotRepresentable(raw)
                if keep_placeholders:
                    chunks.append(part)
                    continue
                chunks.append(Piece(raw[2:-2].strip("-").strip()))
            elif keep_placeholders and piece.call:
                chunks.append(Piece(piece.call))
            elif piece.variants is None:
                chunks += self._flatten(piece.sql, keep_placeholders)
            elif not self._rewriter.coexist:
                target = self._rewriter.targets[0]
                chunks += self._flatten(piece.variants.get(target, piece.variants[self._rewriter.source]), keep_placeholders)
            else:
                source = self._rewriter.source
                expression = self.as_jinja(piece.variants[source], keep_placeholders)
                for dialect, version in piece.variants.items():
                    if dialect != source:
                        expression = f"{self.as_jinja(version, keep_placeholders)} if {_is_target([dialect])} else {expression}"
                chunks.append(Piece(f"({expression})"))
        return chunks


_ONE_SEPARATOR = re.compile(r"""\s*,\s*(?:'[^'\\]*'|"[^"\\]*")\s*\)\s*""")
_AS_TIME = re.compile(r"\bas\s+time\s*\)$", re.IGNORECASE)


def _fused(spans: list[tuple[int, int, str]], text: str, source: str, targets: list[str]) -> set[tuple[int, int]]:
    """Calls read together with the one around them: `md5` in `to_hex(md5(x))`."""
    inner = {("to_hex", "md5"), ("to_hex", "sha256")}
    lengths, splits = ("array_length", "array_size", "cardinality", "len", "length"), ("split", "str_split", "string_split")
    inner |= {(a, b) for a in lengths for b in splits}
    if source == "bigquery":
        inner |= {("to_hex", "cast"), ("to_base64", "cast"), ("unnest", "generate_date_array")}
    names = {(start, end): name.lower() for start, end, name in spans}
    fused = set()
    for (start, end), name in names.items():
        for (inner_start, inner_end), inner_name in names.items():
            before, after = text[start + len(name) : inner_start], text[inner_end:end]
            item = name == "element_at" and inner_name == "split" and after.lstrip().startswith(",")
            whole = (name, inner_name) in inner and after.strip() == ")"
            if source == "bigquery" and start < inner_start and inner_end < end:
                # `array_reverse(split(a, ','))[offset(0)]`: the last item.
                item = item or ((name, inner_name) == ("array_reverse", "split") and bool(_THE_FIRST.fullmatch(after)))
                # The two separators are written there: `replace` does it.
                item = item or (
                    (name, inner_name) == ("array_to_string", "split")
                    and bool(_ONE_SEPARATOR.fullmatch(after))
                    and bool(re.search(r",\s*(?:'[^'\\]+'|\"[^\"\\]+\")\s*\)$", text[inner_start:inner_end]))
                )
                # ClickHouse has no TIME to give to these two.
                timed = name in ("format_time", "time_diff") and inner_name == "cast" and targets == ["clickhouse"]
                if timed and _AS_TIME.search(text[inner_start:inner_end]):
                    fused.add((inner_start, inner_end))
            if start < inner_start and before.strip() == "(" and (whole or item):
                fused.add((inner_start, inner_end))
    return fused


def _rounds_a_division(sql: str) -> bool:
    node = parse(sql, "bigquery")
    return isinstance(node, exp.Round) and node.find(exp.Div, exp.SafeDivide, exp.Avg) is not None


def _cuts_a_division(node: exp.Expr | None, types: dict[str, str], source: str) -> bool:
    """`round`, `floor`, `ceil` or an integer cast over a division or an average that may be of decimals."""
    cast = isinstance(node, exp.Cast) and node.to.this in exp.DataType.INTEGER_TYPES
    if node is None or not (cast or isinstance(node, (exp.Round, exp.Floor, exp.Ceil))):
        return False
    for inner in node.find_all(exp.Div, exp.SafeDivide, exp.Avg):
        average = isinstance(inner, exp.Avg)
        kinds = {kind_of(side, types) for side in ((inner.this,) if average else (inner.this, inner.expression))}
        # Integers: truncated by an exact source, or floating on BigQuery already. Their average is exact on Postgres.
        integers = kinds == {"int64"} and source in _EXACT_DECIMALS and (source == "bigquery" or not average)
        if "float64" in kinds or integers:
            continue
        return True
    return False


def _of_decimals(node: exp.Expr | None, kind: type[exp.Expr], types: dict[str, str]) -> bool:
    """A division or an average that may be of decimals: not of floats, nor of integers only."""
    if not isinstance(node, kind):
        return False
    sides = (node.this,) if isinstance(node, exp.Avg) else (node.this, node.expression)
    kinds = {kind_of(side, types) for side in sides}
    return "float64" not in kinds and kinds != {"int64"}


def _weakest(tiers: Iterable[str]) -> str:
    """A mix is only as sure as its least verified part."""
    return min(tiers, key=CONFIDENCE_ORDER.index)


def _any_translation(problem: Problem, target: str) -> str | None:
    """sqlglot's version even if it doesn't read back the same: only for what was executed."""
    if problem.node is None or problem.translated is None:
        return None
    return _enclosed(problem.translated, parse(problem.translated, target), target)


def _enclosed(sql: str, node: exp.Expr | None, dialect: str) -> str:
    """`f(a, b)` became `a ~ b`: without parentheses, what surrounds it could bind first."""
    if isinstance(node, (exp.Binary, exp.Unary)) and not isinstance(node, exp.Paren) and not _is_single_call(sql, dialect):
        return f"({sql})"
    return sql


def _is_single_call(sql: str, dialect: str) -> bool:
    spans = expression_spans(sqlglot.tokenize(sql, read=dialect), sql, dialect)
    return any((start, end) == (0, len(sql)) for start, end, _ in spans)


def _is_target(dialects: list[str]) -> str:
    if len(dialects) == 1:
        return f"target.type == '{dialects[0]}'"
    return f"target.type in {dialects!r}"


def _key(variants: Variants) -> tuple[tuple[str, str], ...]:
    """Same translation, whatever the placeholders are numbered."""
    numbers: dict[str, str] = {}
    return tuple(
        (d, _PLACEHOLDER.sub(lambda m: numbers.setdefault(m.group(0), f"__jinja_{len(numbers)}__"), sql))
        for d, sql in variants.items()
    )


def _jinja_string(text: str) -> str:
    text = text.replace("\\", "\\\\")
    if "'" not in text:
        return f"'{text}'"
    return '"' + text.replace('"', '\\"') + '"'


def _interval(node: exp.Expr, negate: bool) -> int | None:
    """A whole number of units; anything computed is left to a human."""
    if isinstance(node, exp.Neg):
        return _interval(node.this, not negate)
    if not isinstance(node, exp.Literal) or not node.this.lstrip("-").isdigit():
        return None
    return -int(node.this) if negate else int(node.this)
