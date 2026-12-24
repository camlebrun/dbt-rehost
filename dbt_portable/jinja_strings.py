"""SQL held in a Jinja string, such as `{{ my_macro("ifnull(a, b)") }}`. What the macro does
with it can't be known from here, so it is reported and never rewritten."""

from __future__ import annotations

import re
from collections.abc import Iterable

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from dbt_portable.constants import CONFIDENCE_SQLGLOT, SUPPORT_NO_MACRO
from dbt_portable.findings import Match
from dbt_portable.jinja_mask import inside_spans
from dbt_portable.rules_base import Rule
from dbt_portable.sql_detector import SqlDetector, expression_spans

_JINJA = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.DOTALL)
_STRING = re.compile(r"'((?:[^'\\]|\\.)*)'|\"((?:[^\"\\]|\\.)*)\"", re.DOTALL)
#: Already chosen per dialect, or a message for a human.
_NOT_SQL = re.compile(r"target\.type|raise_compiler_error|\blog\(|\bwarn\(")


class JinjaStringRule(Rule):
    support = SUPPORT_NO_MACRO
    confidence = CONFIDENCE_SQLGLOT
    fixable = False

    def __init__(self, source: str, targets: Iterable[str]) -> None:
        self._source = source
        self._detectors = {t: SqlDetector(source, t) for t in targets}

    def find(self, text: str) -> list[Match]:
        skipped = self._skipped_spans(text)
        matches = []
        for jinja in _JINJA.finditer(text):
            if inside_spans(jinja.start(), skipped) or _NOT_SQL.search(jinja.group(0)):
                continue
            for string in _STRING.finditer(jinja.group(0)):
                sql = string.group(1) if string.group(1) is not None else string.group(2)
                problems = self._problems(sql) if "(" in sql else {}
                if not problems:
                    continue
                start = jinja.start() + string.start()
                names = ", ".join(dict.fromkeys(name for names in problems.values() for name in names))
                matches.append(
                    Match(
                        line=text.count("\n", 0, start) + 1,
                        snippet=string.group(0),
                        macro=f"{names} differs on {', '.join(problems)}: rewrite the string by hand",
                        kind="SQL in a Jinja string",
                        support=self.support,
                        confidence=self.confidence,
                        start=start,
                        end=jinja.start() + string.end(),
                        dialects=tuple(problems),
                    )
                )
        return matches

    def _problems(self, sql: str) -> dict[str, list[str]]:
        try:
            spans = list(expression_spans(sqlglot.tokenize(sql, read=self._source), sql, self._source))
        except SqlglotError:
            return {}
        found: dict[str, list[str]] = {}
        for target, detector in self._detectors.items():
            for start, end, name in spans:
                problem = detector.check(sql[start:end], name)
                # A name sqlglot doesn't know: more likely a sentence than a function.
                if problem and problem.node is not None and not problem.node.find(exp.Anonymous):
                    found.setdefault(target, []).append(name)
        return found
