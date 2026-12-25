"""What SQL from another source than BigQuery means, from the evidence that already exists.

`evidence.json` says which SQL gives, on each dialect, the values of a BigQuery expression. Read
the other way: DuckDB runs `upper(s)` as BigQuery does, so the rule proven for ClickHouse applies
to a DuckDB model too. What can't be read that way is reported as soon as either side is known
to differ for this function.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlglot import exp

from dbt_portable.chain import Types, kind_of
from dbt_portable.dialects import dialect_sql
from dbt_portable.evidence import MACRO, NATIVE, SQLGLOT, UNCHANGED, Evidence, Verdict, executed, executed_key, function_key
from dbt_portable.sql_detector import CONDITION, DIVISION, INTERVAL, SUBTRACTION, generate, parse

#: `regexp_replace(a, b, c)` replaces one match there, all of them on the others.
_REPLACE_THE_FIRST = frozenset({"duckdb", "postgres"})
#: `array_agg(a)` has no NULL there.
_LEAVES_NULLS_OUT = frozenset({"clickhouse", "snowflake"})
#: `7 / 2` is 3 there, 3.5 on the others.
_DROPS_DECIMALS = frozenset({"postgres", "trino"})
#: One name for a DATE and a TIMESTAMP, and the result depends on which: the SQL doesn't say.
_DATE_OR_TIMESTAMP = {"TimestampTrunc": "DateTrunc", "TimestampAdd": "DateAdd", "TimestampSub": "DateSub"}
_DATE_OR_TIMESTAMP |= {name: name for name in _DATE_OR_TIMESTAMP.values()}
#: `date_trunc('month', d)` on a DATE gives a TIMESTAMP there, with a time zone on Postgres. A
#: DATE on the others. The same for `d + interval 1 day`, without a time zone.
_TRUNC_GIVES = {"duckdb": "timestamp", "postgres": "timestamptz"}
#: Text functions that take a NULL for an empty text.
_NULL_IS_EMPTY = frozenset({"duckdb", "postgres"})
#: `extract(dow from d)` goes from 1, Monday, to 7. From 0, Sunday, to 6 on the others.
_WEEK_FROM_ONE = frozenset({"trino", "clickhouse"})
#: Digits after the point of a DECIMAL written without any. None: all of them are kept.
_DECIMALS = {"postgres": None, "duckdb": 3, "snowflake": 0, "trino": 0, "clickhouse": 0}
#: `j ->> 'a'` and the like give the text of an object there. NULL on Trino.
_TEXT_OF_AN_OBJECT = frozenset({"clickhouse", "duckdb", "postgres", "snowflake"})
#: Bytes on ClickHouse, characters elsewhere.
_CHARACTERS = (exp.Left, exp.Length, exp.Lower, exp.Pad, exp.Reverse, exp.Right, exp.StrPosition, exp.Substring, exp.Upper)


_CLOCK_PARTS = (exp.Hour, exp.Minute, exp.Second)
_DAY_PARTS = (exp.Day, exp.DayOfMonth, exp.DayOfWeek, exp.DayOfWeekIso, exp.DayOfYear, exp.WeekOfYear)
_DATE_PARTS = (exp.Extract, exp.Year, exp.Quarter, exp.Month, *_DAY_PARTS, *_CLOCK_PARTS)

_TESTS = (exp.Predicate, exp.Connector, exp.Not, exp.StartsWith, exp.EndsWith, exp.Contains, exp.RegexpLike)


@dataclass(frozen=True)
class Difference:
    """The target returns another value for this SQL."""

    #: What to write instead, or None when a human has to decide.
    sql: str | None = None
    #: Said to that human, when there is more to say than usual.
    reason: str = ""


def difference(
    fragment: str,
    name: str,
    source: str,
    target: str,
    windowed: bool,
    evidence: Evidence,
    whole: str = "",
    types: Types | None = None,
) -> Difference | None:
    """None when nothing is known to differ. `whole` is the fragment before what it contains was
    replaced by placeholders."""
    node, written, types = parse(fragment, source), parse(whole or fragment, source), types or {}
    if name == DIVISION:
        return _division(node, written, source, target, types)
    if name == INTERVAL:
        return _interval(node, written, source, target, types)
    if source == "clickhouse" and isinstance(node, _TESTS):
        if target == "snowflake" and isinstance(node, exp.RegexpLike):
            text, pattern = (side.sql(target) for side in (node.this, node.expression))
            found = f"REGEXP_INSTR({text}, {pattern}) > 0"  # REGEXP_LIKE reads the whole text there
            return Difference(f"CAST({found} AS INTEGER)" if name == CONDITION else found)
        # 0 or 1 as a column. A condition as everywhere else in a WHERE.
        test = generate(node, target)
        return Difference(f"CAST({test} AS INTEGER)" if test and name == CONDITION else test)
    if (source, target, name) == ("postgres", "trino", CONDITION) and node is not None and node.find(exp.ILike, exp.RegexpLike):
        return Difference(generate(node, target))  # `ilike` and `~` don't exist there
    if target == "clickhouse" and isinstance(node, exp.ILike):
        return Difference(f"toBool({generate(node, target)})")
    if source == "clickhouse" and isinstance(node, _CHARACTERS) and not name.lower().endswith("utf8"):
        return Difference()  # it counts bytes
    if source in _REPLACE_THE_FIRST and target not in _REPLACE_THE_FIRST and isinstance(node, exp.RegexpReplace):
        return _regexp_replace(node, target)
    if name == SUBTRACTION:
        interval = {"trino", "bigquery"}  # there; a number of days elsewhere
        return Difference() if (source in interval) != (target in interval) else None
    if source == "trino" and isinstance(node, (exp.FromISO8601Timestamp, exp.FromISO8601TimestampNanos)):
        if target not in ("duckdb", "postgres") or name.lower().endswith("_nanos"):
            return Difference()
        # It stops at the millisecond.
        return Difference(f"DATE_TRUNC('MILLISECONDS', {generate(node, target)})")
    if source == "snowflake" and isinstance(written, exp.Cast) and isinstance(written.this, exp.JSONExtract):
        return Difference()  # `parse_json(j):a::varchar`: the text of an object there
    if node is not None and _known_to_differ(node, written, name, source, target):
        return Difference()
    if source == "clickhouse" and isinstance(node, (exp.Lag, exp.Lead)):
        return None  # the same for a Nullable column, and the report says so: see sql_rewriter.py
    meaning = _in_bigquery(node)
    key = function_key(meaning, windowed, fragment)
    kind, _, rest = (key or "").partition(" ")
    if kind in _DATE_OR_TIMESTAMP:
        columns = node.find_all(exp.Column) if node else ()
        unknown = any(kind_of(column, types) is None for column in columns)
        if target == "bigquery" and source != "bigquery" and unknown:
            return Difference()  # one function per type there, and the type isn't known
        if _DATE_OR_TIMESTAMP[kind] == "DateTrunc":
            return Difference() if _TRUNC_GIVES.get(source) != _TRUNC_GIVES.get(target) else None
        added = [_special(v) for d in (source, target) if (v := evidence(d, f"{_DATE_OR_TIMESTAMP[kind]} {rest}"))]
        return Difference() if len(set(added)) > 1 else None
    on_source, on_target = (evidence(d, key) if key else None for d in (source, target))
    if on_source is None or on_target is None:
        item = isinstance(node, exp.Bracket) and isinstance(node.this, exp.Split)  # counted from 0 or 1
        return Difference() if item or (target == "clickhouse" and isinstance(node, _CHARACTERS)) else None
    if node is None or meaning is None or not _proven(node, meaning, source, windowed, on_source):
        return Difference() if _special(on_source) or _special(on_target) else None
    if on_target.step == NATIVE:
        return Difference(dialect_sql(meaning, target, windowed))
    if on_target.step is None or (not on_target.portable and on_target.step == MACRO):
        return Difference()
    if on_target.step == SQLGLOT:  # `meaning` says more: NULL when nothing matches, only a scalar...
        proven, direct = generate(meaning, target), generate(node, target)
        return Difference(proven) if proven != direct else None
    return None


def never_executed(written: exp.Expr | None, source: str, target: str, evidence: Evidence) -> Difference | None:
    """A function no case has, for a pair that was measured. sqlglot has a translation, and nobody
    saw its value: `cast(a as DateTime)` for an ISO text gave NULL on ClickHouse."""
    known = executed().get(f"{source} -> {target}")
    if known is None or written is None or executed_key(written) in known:
        return None
    if isinstance(written, exp.Cast) and "__jinja_" in written.to.sql(source):
        return None  # `cast(a as {{ dbt.type_string() }})`: dbt gives the type
    key = function_key(_in_bigquery(written))
    if key and all((v := evidence(d, key)) and v.step is not None for d in (source, target)):
        return None  # the same as a BigQuery function on both sides
    return Difference(reason=f"never executed from {source} to {target}: check the value by hand")


def _known_to_differ(node: exp.Expr, whole: exp.Expr | None, name: str, source: str, target: str) -> bool:
    """What no case of `cases.yml` covers. Each line was executed on the engines."""
    if isinstance(node, (exp.DateDiff, exp.TimestampDiff)):
        # Whole units between two TIMESTAMP on Trino, boundaries elsewhere. A week starts on
        # Sunday or on Monday.
        return source == "trino" or (node.text("unit") or "").upper().startswith("WEEK")
    if isinstance(node, exp.Extract) and node.name.upper() in ("DOW", "DAYOFWEEK"):
        return (source in _WEEK_FROM_ONE) != (target in _WEEK_FROM_ONE)
    if isinstance(node, exp.Cast) and node.to.is_type(exp.DType.DECIMAL) and not node.to.expressions:
        return _DECIMALS.get(source) != _DECIMALS.get(target)
    if isinstance(node, exp.Cast) and node.to.this in exp.DataType.INTEGER_TYPES and "clickhouse" in (source, target):
        value = whole.this.unnest() if isinstance(whole, exp.Cast) else None
        return isinstance(value, exp.Div) or (value is not None and _has_decimals(value))  # truncated there
    if isinstance(node, (exp.ConvertTimezone, exp.AtTimeZone)):
        return target == "trino"  # with a time zone there
    if isinstance(node, exp.ToChar):
        return True  # a format sqlglot didn't read
    if isinstance(node, exp.ArrayAgg):
        return (source in _LEAVES_NULLS_OUT) != (target in _LEAVES_NULLS_OUT)
    if isinstance(node, exp.TimeToUnix):
        return source == "trino"  # in the time zone of the session there, when the TIMESTAMP has none
    if isinstance(node, (exp.TimeToStr, exp.StrToTime, exp.StrToDate)) and '"' in node.text("format"):
        return True  # `"T"` is a T on Postgres and Snowflake only, and Snowflake's emulator prints the quotes
    if isinstance(node, exp.StringToArray):
        return target == "snowflake"  # STRTOK_TO_ARRAY leaves empty items out
    if isinstance(node, exp.TimeToStr) and target == "snowflake":
        return not isinstance(whole.this if whole else node.this, exp.Cast)  # the emulator needs a type
    if isinstance(node, exp.Concat):
        return (source in _NULL_IS_EMPTY) != (target in _NULL_IS_EMPTY)
    if isinstance(node, exp.SplitPart):
        return "trino" in (source, target)  # NULL there when there is no such part, '' elsewhere
    if isinstance(node, exp.JSONExtractScalar) and source in _TEXT_OF_AN_OBJECT:
        return {source, target} != {"duckdb", "snowflake"}  # spaces, `1.50`, or NULL
    if isinstance(node, exp.Quantile):
        return source == "clickhouse"  # `quantileExact(0.5)`: the value above the middle there
    if isinstance(node, exp.RegexpExtract):
        return source == "duckdb"  # '' there when nothing matches
    if isinstance(node, (exp.Bracket, exp.ArrayToString)) and whole is not None and whole.find(exp.ArrayAgg):
        return True  # NULLs are kept or not, and put first or last
    # Milliseconds of a TIMESTAMP, or the TIMESTAMP of milliseconds.
    return source == "duckdb" and name.lower() == "epoch_ms"


def _in_bigquery(node: exp.Expr | None) -> exp.Expr | None:
    sql = generate(node, "bigquery") if node is not None else None
    return parse(sql, "bigquery") if sql else None


def _special(verdict: Verdict) -> bool:
    """sqlglot's reading isn't enough there."""
    return verdict.step in (NATIVE, None) or not verdict.portable


def _proven(node: exp.Expr, meaning: exp.Expr, source: str, windowed: bool, verdict: Verdict) -> bool:
    """Whether `node` is the SQL that was executed on the source for `meaning`."""
    if verdict.step == NATIVE:
        executed = dialect_sql(meaning, source, windowed)
    elif verdict.step == UNCHANGED:
        executed = generate(meaning, "bigquery")
    elif verdict.step in (SQLGLOT, MACRO):
        executed = generate(meaning, source)
    else:
        return False
    back = parse(executed, source) if executed else None
    return back is not None and generate(back, source) == generate(node, source)


def _division(node: exp.Expr | None, written: exp.Expr | None, source: str, target: str, types: Types) -> Difference | None:
    if source != target and {source, target} == _DROPS_DECIMALS and isinstance(written, exp.Div):
        # `extract(doy from d) / 7`: a NUMERIC on Postgres, with decimals. An integer on Trino.
        return Difference() if _is_date_part(written.this) or _is_date_part(written.expression) else None
    if (source in _DROPS_DECIMALS) == (target in _DROPS_DECIMALS):
        return None
    if not isinstance(node, exp.Div):
        return Difference()
    sides = [kind_of(side, types) for side in ((written.this, written.expression) if isinstance(written, exp.Div) else ())]
    if {"numeric", "float64"}.intersection(sides):
        return None
    if source in _DROPS_DECIMALS:
        return Difference()  # integers or not: the types aren't in the SQL
    return Difference(generate(node, target))


def _is_date_part(side: exp.Expr) -> bool:
    """Whether `EXTRACT` decides of the type: not once it is in a cast, or in another function."""
    if isinstance(side, (exp.Binary, exp.Unary)):  # Paren and Neg too
        return any(_is_date_part(child) for child in side.iter_expressions())
    return isinstance(side, _DATE_PARTS)


def _regexp_replace(node: exp.Expr, target: str) -> Difference | None:
    """Without the flag `g`, DuckDB and Postgres replace the first match. The others replace them all."""
    flags, replacement = node.args.get("modifiers"), node.args.get("replacement")
    if target not in ("clickhouse", "snowflake", "trino"):
        return None
    if node.args.get("position") or node.args.get("occurrence") or not isinstance(replacement, exp.Literal):
        return Difference()
    if flags is not None and not (isinstance(flags, exp.Literal) and flags.this == "g"):
        return Difference(reason="its flags aren't written the same way there: check it by hand")
    if target == "trino" and (flags is None or "\\" in replacement.this or "$" in replacement.this):
        why = "it replaces every match there, not the first one" if flags is None else "a group is written $1 there, not \\1"
        return Difference(reason=f"{why}: check it by hand")
    arguments = ", ".join(part.sql(target) for part in (node.this, node.expression, replacement))
    if target == "clickhouse":
        return Difference(f"{'replaceRegexpAll' if flags else 'replaceRegexpOne'}({arguments})")
    if flags is None:  # from its documentation: the emulator refuses it
        return Difference(reason=f"it replaces every match there. Never executed: REGEXP_REPLACE({arguments}, 1, 1)")
    return Difference(f"REGEXP_REPLACE({arguments})")


def _interval(node: exp.Expr | None, written: exp.Expr | None, source: str, target: str, types: Types) -> Difference | None:
    """`d + interval 1 day`: a DATE becomes a TIMESTAMP, or not."""
    if node is None or written is None:
        return Difference()
    if target == "bigquery" and source != "bigquery" and kind_of(written.this, types) is None:
        return Difference()  # a DATE plus an interval is a DATETIME there
    if kind_of(written.this, types) != "timestamp" and (source in _TRUNC_GIVES) != (target in _TRUNC_GIVES):
        return Difference()
    if target == "snowflake" and source not in _TRUNC_GIVES and kind_of(written.this, types) is None:
        return Difference()  # the emulator gives a TIMESTAMP for a DATE, with DATEADD too
    return Difference(generate(node, target))


def _has_decimals(node: exp.Expr) -> bool:
    return kind_of(node, {}) in ("numeric", "float64")
