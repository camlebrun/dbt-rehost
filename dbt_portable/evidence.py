"""What was executed, and which way of writing each BigQuery function returned the same
values as BigQuery. `evidence.json` is written by `conformance/run.py`, never by hand.

Indexed by function per target dialect, never by pair: BigQuery is the reference.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from sqlglot import exp

from dbt_portable.constants import CONFIDENCE_EMULATOR, CONFIDENCE_RUN
from dbt_portable.sql_detector import format_text

EVIDENCE_PATH = Path(__file__).parent / "evidence.json"

UNCHANGED, MACRO, SQLGLOT, NATIVE = "unchanged", "macro", "sqlglot", "native"
#: The arbitration order: the first step whose cases all pass is the one written.
STEPS = (UNCHANGED, MACRO, SQLGLOT, NATIVE)

# The amount or position changes what an engine accepts: `interval 1 day`, `interval n day`.
_AMOUNT: dict[type[exp.Expr], str] = {
    exp.DateAdd: "expression",
    exp.DateSub: "expression",
    exp.TimestampAdd: "expression",
    exp.TimestampSub: "expression",
    exp.Substring: "start",
}
# A wrapper around the operand that changes what the function does.
_WRAPPERS = (exp.Distinct, exp.IgnoreNulls, exp.RespectNulls, exp.HavingMax, exp.Limit, exp.Order)
#: No case can hold what they return: it changes at each run.
_CHANGES_EACH_RUN = (exp.CurrentDate, exp.CurrentDatetime, exp.CurrentTime, exp.CurrentTimestamp, exp.Rand, exp.Uuid)
_IGNORED_ARGS = {"this", "expressions", "unit", "big_int", "binary", "position"}


@dataclass(frozen=True)
class Verdict:
    #: The step to write, or None if every one of them returned another value.
    step: str | None
    confidence: str
    #: Whether SQL that reads the same on the target also returns the same: `coalesce(a, b)`,
    #: where `ifnull(a, b)` has to be written differently.
    portable: bool = True
    #: What executed it, with its version, and when.
    engine: str = ""
    date: str = ""
    #: What still differs, depending on the type of a column.
    caveat: str = ""
    #: Without a step: what went wrong with the best attempt.
    failure: str = ""


Evidence = Callable[[str, str], "Verdict | None"]


def function_key(node: exp.Expr | None, windowed: bool = False, text: str = "") -> str | None:
    """The function and the shape of its arguments: evidence for `string_agg(a, ',')` says
    nothing of `string_agg(distinct a)`."""
    if node is None:  # sqlglot can't read `repeat(...)`
        call = re.match(r"\w+(?=\()", text)
        return f"call {call.group(0).lower()}" if call else None
    parts = [type(node).__name__]
    operand = node.this
    while isinstance(operand, _WRAPPERS) or (operand is not None and isinstance(node, (exp.Bracket, exp.ArraySize))):
        parts.append(type(operand).__name__)
        if not isinstance(operand, _WRAPPERS):
            break
        operand = operand.this
    if isinstance(node, exp.TimeToStr) and isinstance(operand, exp.TsOrDsToTime):
        parts.append("time")  # `format_time`, where the others format a date or a timestamp
    if isinstance(node, (exp.LowerHex, exp.ToBase64)) and isinstance(operand, exp.Cast):
        parts.append("bytes")
    if isinstance(node, exp.Extract):
        parts.append(node.name.upper())
    if isinstance(node, (exp.In, exp.Unnest)):
        return " ".join([*parts, *_array_shape(node)])
    unit = node.args.get("unit")
    if unit is not None:
        name = unit.name.upper()
        parts.append(f"WEEK({name})" if isinstance(unit, exp.WeekStart) else "WEEK(MONDAY)" if name == "ISOWEEK" else name)
    for name, value in sorted(node.args.items()):
        if name in _IGNORED_ARGS or not value:
            continue
        if isinstance(value, exp.DataType):
            parts.append(value.sql("bigquery"))
        elif name == "format":
            parts.append(_directives(value))
        elif _AMOUNT.get(type(node)) == name:
            parts.append(_amount(node, value))
        else:
            parts.append(name)
    if isinstance(node, exp.Trim) and node.args.get("position"):
        parts.append(str(node.args["position"]).lower())
    if windowed:
        parts.append("over")
    return " ".join(parts)


def _amount(node: exp.Expr, value: object) -> str:
    if isinstance(value, exp.Literal):  # `substr(s, 0, 2)` starts before the text on most engines
        return "zero" if isinstance(node, exp.Substring) and value.this == "0" else "number"
    return "negative" if isinstance(value, exp.Neg) else "computed"


def _array_shape(node: exp.Expr) -> list[str]:
    """`unnest([1, 2])` and `a in unnest([1, 2])`, apart from the same with a column."""
    array = node.args.get("unnest") if isinstance(node, exp.In) else node
    if array is None:
        return ["query"] if node.args.get("query") else []
    values = array.expressions[0] if isinstance(array, exp.Unnest) and array.expressions else None
    if isinstance(values, exp.GenerateDateArray):
        step = values.args.get("step")
        return ["dates", step.text("unit").upper() if isinstance(step, exp.Interval) else "computed"]
    shape = "list" if isinstance(values, exp.Array) and values.expressions else "computed"
    return ["unnest", shape] if isinstance(node, exp.In) else [shape]


def can_be_executed(node: exp.Expr) -> bool:
    """Whether a case could hold its value: not `current_date()`."""
    return not isinstance(node, _CHANGES_EACH_RUN)


def measured(target: str) -> bool:
    """Whether the functions of BigQuery were executed on `target` at all."""
    return target in _bundled()


def executed_key(node: exp.Expr | None) -> str | None:
    """The function, for `executed.json`. Whatever window it is over."""
    if isinstance(node, exp.Anonymous):
        return f"call {node.name.lower()}"
    return function_key(node) if node is not None else None


@lru_cache(maxsize=1)
def executed() -> dict[str, frozenset[str]]:
    """`source -> target` -> the functions with a case that gave the source's value there. Written
    by conformance/pairs.py. A pair that isn't in it was never measured."""
    path = EVIDENCE_PATH.with_name("executed.json")
    return {pair: frozenset(keys) for pair, keys in json.loads(path.read_text(encoding="utf-8")).items()} if path.exists() else {}


def _directives(value: object) -> str:
    if not isinstance(value, exp.Literal):
        return "computed"
    directives = "".join(sorted(set(re.findall(r"%[-EO]?.", value.this))))
    return f"{directives} text" if format_text(value.this) else directives  # `T` is a pattern on some engines


@lru_cache(maxsize=1)
def _bundled() -> dict[str, dict]:
    return json.loads(EVIDENCE_PATH.read_text(encoding="utf-8")) if EVIDENCE_PATH.exists() else {}


def bundled_evidence(target: str, key: str) -> Verdict | None:
    """What was executed on `target` for this function, or None if nothing was."""
    entry = _bundled().get(target)
    if entry is None or key not in entry["functions"]:
        return None
    function = entry["functions"][key]
    confidence = CONFIDENCE_EMULATOR if entry["emulator"] else CONFIDENCE_RUN
    return Verdict(
        function["step"],
        confidence,
        function.get("portable", True),
        entry["engine"],
        entry["date"],
        function.get("caveat", ""),
        _failure(function, entry["engine"]),
    )


def _failure(function: dict, engine: str) -> str:
    attempts = [(case, a) for cases in function.get("failures", {}).values() for case, a in cases.items()]
    if not attempts:
        return ""
    for case, attempt in attempts:
        if isinstance(attempt["got"], list):
            return f"On {engine}, `{attempt['sql']}` doesn't return the values BigQuery gives for `{case}`."
    return f"No known way of writing it runs on {engine}."
