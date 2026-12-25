"""`partition_by={'field': ..., 'data_type': ...}`: BigQuery's own way of storing a table. dbt-duckdb and dbt-clickhouse read
the same setting as names of columns, and refuse the model."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator

from dbt_portable.constants import CONFIDENCE_RUN, SUPPORT_CONFIG_WARNING, SUPPORT_NO_MACRO, SUPPORT_TARGET_TERNARY
from dbt_portable.findings import Match
from dbt_portable.incremental import _closing_paren
from dbt_portable.jinja_mask import inside_spans
from dbt_portable.rules_base import RegexRule, Rule

#: The adapters that fail on it. The others were seen to leave it out (Postgres, Snowflake, Trino), by conformance/project.py.
REFUSES_A_DICT = frozenset({"clickhouse", "duckdb"})

_CONFIG_CALL = re.compile(r"\bconfig\s*\(")
_COMMA = re.compile(r"[ \t]*,[ \t]*\n?[ \t]*")
_ARGUMENT = re.compile(r"\bpartition_by\s*=\s*(?=\{)")
_YAML = re.compile(
    r"^[ \t]*\+?partition_by:[ \t]*(?:\{.*|(?:#.*)?\n[ \t]+(?:field|data_type|granularity|range):.*)$", re.MULTILINE
)


class PartitionRule(Rule):
    """How a table is stored changes none of its rows: `migrate` removes the setting, `coexist` keeps it for the source."""

    support = SUPPORT_TARGET_TERNARY
    confidence = CONFIDENCE_RUN

    def __init__(self, targets: Iterable[str], coexist: bool) -> None:
        self._targets = tuple(t for t in targets if t in REFUSES_A_DICT)
        self._coexist = coexist

    def _found(self, text: str) -> Iterator[tuple[int, int, int]]:
        """(start of the argument, start of its value, end)"""
        skipped = self._skipped_spans(text)
        for call in _CONFIG_CALL.finditer(text):
            end = _closing_paren(text, call.end() - 1)
            for m in _ARGUMENT.finditer(text, call.end(), end or call.end()):
                last = _closing_paren(text, m.end())
                if last is not None and not inside_spans(m.start(), skipped):
                    yield m.start(), m.end(), last + 1

    def _by_hand(self, text: str, start: int) -> bool:
        """`insert_overwrite` replaces partitions: dbt-clickhouse needs them, in its own SQL."""
        call = max(m.start() for m in _CONFIG_CALL.finditer(text, 0, start))
        end = _closing_paren(text, text.index("(", call)) or start
        return "clickhouse" in self._targets and "insert_overwrite" in text[call:end]

    def _written(self, text: str, value: int, end: int) -> str:
        test = " or ".join(f"target.type == '{t}'" for t in self._targets)
        return f"(none if {test} else {text[value:end]})"

    def find(self, text: str) -> list[Match]:
        return [
            Match(
                line=text.count("\n", 0, start) + 1,
                snippet=text[start:end],
                macro="insert_overwrite needs it on clickhouse, written as SQL: partition_by='toYYYYMM(day)'"
                if self._by_hand(text, start)
                else f"partition_by={self._written(text, value, end)}"
                if self._coexist
                else "removed: it changes no row",
                kind="partition_by of BigQuery",
                support=SUPPORT_NO_MACRO if self._by_hand(text, start) else self.support,
                confidence=self.confidence,
                start=start,
                end=end,
                dialects=self._targets,
            )
            for start, value, end in (self._found(text) if self._targets else ())
        ]

    def fix(self, text: str) -> str:
        for start, value, end in reversed(list(self._found(text)) if self._targets else []):
            if self._by_hand(text, start):
                continue
            if self._coexist:
                text = text[:value] + self._written(text, value, end) + text[end:]
                continue
            # What follows takes its place. For the last argument, the comma before it goes too.
            comma = _COMMA.match(text, end)
            before = text[:start] if comma else re.sub(r",\s*$", "", text[:start])
            text = before + text[comma.end() if comma else end :]
        return text


def build_partition_rules(targets: Iterable[str], coexist: bool) -> tuple[list[Rule], list[Rule]]:
    """(rules for .sql files, rules for .yml files)"""
    refused = [t for t in targets if t in REFUSES_A_DICT]
    if not refused:
        return [], []
    reported = RegexRule(
        pattern=_YAML,
        kind=lambda m: "partition_by of BigQuery",
        describe=lambda m: f"{', '.join(refused)} refuses it: set it in the config of the models, or only for BigQuery",
        support=SUPPORT_CONFIG_WARNING,
        confidence=CONFIDENCE_RUN,
        fixable=False,
    )
    return [PartitionRule(refused, coexist)], [reported]
