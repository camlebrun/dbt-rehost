"""Incremental strategies: those an adapter in scope doesn't support, and the missing one that
would make an adapter duplicate rows."""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

from dbt_portable.constants import CONFIDENCE_RUN, CONFIDENCE_SQLGLOT, SUPPORT_CONFIG_WARNING, SUPPORT_TARGET_TERNARY
from dbt_portable.findings import Match
from dbt_portable.jinja_mask import inside_spans
from dbt_portable.rules_base import RegexRule, Rule

# Strategies each adapter accepts, read from the adapter packages themselves:
# `valid_incremental_strategies()` for snowflake/trino/duckdb/postgres, the
# validation macro for bigquery, `calculate_incremental_strategy` for clickhouse.
# One entry per dialect, never per pair. A dialect missing here is reported as
# unknown, not assumed to work.
INCREMENTAL_STRATEGIES: dict[str, frozenset[str]] = {
    "bigquery": frozenset({"merge", "insert_overwrite", "microbatch"}),
    "clickhouse": frozenset({"legacy", "append", "delete_insert", "delete+insert", "insert_overwrite", "microbatch"}),
    # merge and microbatch need DuckDB 1.4 or later.
    "duckdb": frozenset({"append", "delete+insert", "merge", "microbatch"}),
    "postgres": frozenset({"append", "delete+insert", "merge", "microbatch"}),
    "snowflake": frozenset({"append", "delete+insert", "insert_overwrite", "merge", "microbatch"}),
    "trino": frozenset({"append", "delete+insert", "merge", "microbatch"}),
}

# A strategy computed with Jinja is not a literal, so neither pattern matches it.
_SQL_PATTERN = re.compile(r"\bincremental_strategy\s*=\s*(?P<q>['\"])(?P<strategy>[\w+]+)(?P=q)\s*(?=[,)])")
_YAML_PATTERN = re.compile(
    r"^[ \t]*\+?incremental_strategy:[ \t]*(?P<q>['\"]?)(?P<strategy>[\w+]+)(?P=q)[ \t]*(?:#.*)?$", re.MULTILINE
)


def build_incremental_strategy_rules(dialects: Iterable[str]) -> tuple[Rule, Rule]:
    """(rule for .sql files, rule for .yml files)"""
    in_scope = sorted(set(dialects))

    def _unsupported(strategy: str) -> list[str]:
        return [d for d in in_scope if strategy not in INCREMENTAL_STRATEGIES.get(d, frozenset())]

    def _describe(m: re.Match) -> str:
        return "not guaranteed on " + ", ".join(
            d if d in INCREMENTAL_STRATEGIES else f"{d} (support unknown)" for d in _unsupported(m.group("strategy"))
        )

    def _rule(pattern: re.Pattern) -> Rule:
        return RegexRule(
            pattern=pattern,
            kind=lambda m: f"incremental_strategy: {m.group('strategy')}",
            describe=_describe,
            support=SUPPORT_CONFIG_WARNING,
            confidence=CONFIDENCE_SQLGLOT,
            fixable=False,
            applies=lambda m: bool(_unsupported(m.group("strategy"))),
        )

    return _rule(_SQL_PATTERN), _rule(_YAML_PATTERN)


# dbt-trino has no default strategy of its own: dbt's applies, `append`, which ignores
# `unique_key` and adds the same rows again at every run. The other adapters all replace
# them (read from the adapter packages, and executed by conformance/project.py).
APPENDS_BY_DEFAULT = frozenset({"trino"})

_CONFIG_CALL = re.compile(r"\bconfig\s*\(")
_HAS_KEY = re.compile(r"\bunique_key\s*=(?!=)")
_HAS_STRATEGY = re.compile(r"\bincremental_strategy\s*=(?!=)")
_MATERIALIZED = re.compile(r"\bmaterialized\s*=\s*(?P<value>['\"]\w+['\"]|[^,)]+)")
_YAML_KEY = re.compile(r"^(?P<indent>[ \t]*)(?P<plus>\+?)unique_key:.*$", re.MULTILINE)


class MissingStrategyRule(Rule):
    """An incremental model with a `unique_key` and no strategy, for a target that would
    then append. `elsewhere`: a .yml file of the project sets a strategy, which this one
    could contradict, so it is only reported."""

    support = SUPPORT_TARGET_TERNARY
    confidence = CONFIDENCE_RUN

    def __init__(self, targets: Iterable[str], coexist: bool, elsewhere: bool, yml: bool) -> None:
        self._targets = tuple(t for t in targets if t in APPENDS_BY_DEFAULT)
        self._coexist = coexist
        self._elsewhere = elsewhere
        self._yml = yml

    def _value(self) -> str:
        if not self._coexist:
            return "merge" if self._yml else "'merge'"
        test = " or ".join(f"target.type == '{t}'" for t in self._targets)
        value = f"'merge' if {test} else none"
        return f'"{{{{ {value} }}}}"' if self._yml else f"({value})"

    def _missing(self, text: str) -> list[tuple[int, int, int, str, bool]]:
        """(start, end, where to insert, what, whether it can be written)"""
        if not self._targets:
            return []
        skipped = self._skipped_spans(text)
        found = self._in_yml(text) if self._yml else self._in_sql(text)
        return [f for f in found if not inside_spans(f[0], skipped)]

    def _in_sql(self, text: str) -> Iterable[tuple[int, int, int, str, bool]]:
        for m in _CONFIG_CALL.finditer(text):
            end = _closing_paren(text, m.end() - 1)
            if end is None:
                continue
            arguments = text[m.end() : end]
            key, materialized = _HAS_KEY.search(arguments), _MATERIALIZED.search(arguments)
            if not key or _HAS_STRATEGY.search(arguments):
                continue
            # Set in a .yml file when it isn't here: `unique_key` in a snapshot isn't about this.
            kind = materialized.group("value").strip("'\"") if materialized else None
            if kind not in (None, "incremental") or (kind is None and "{% snapshot" in text):
                continue
            at = m.end() + key.start()
            yield m.start(), end + 1, at, f"incremental_strategy={self._value()}, ", kind == "incremental"

    def _in_yml(self, text: str) -> Iterable[tuple[int, int, int, str, bool]]:
        for m in _YAML_KEY.finditer(text):
            siblings = _siblings(text, m.start(), m.group("indent"))
            keys = {k.lstrip("+") for k in siblings}
            if "incremental_strategy" in keys or siblings.get(f"{m.group('plus')}materialized") != "incremental":
                continue
            line = f"{m.group('indent')}{m.group('plus')}incremental_strategy: {self._value()}\n"
            yield m.start(), m.end(), m.start(), line, True

    def find(self, text: str) -> list[Match]:
        return [
            Match(
                line=text.count("\n", 0, start) + 1,
                snippet=text[start:end],
                macro=added.strip().rstrip(","),
                kind="unique_key without incremental_strategy",
                support=self.support if writable and not self._elsewhere else SUPPORT_CONFIG_WARNING,
                confidence=self.confidence,
                start=start,
                end=end,
                dialects=self._targets,
            )
            for start, end, _, added, writable in self._missing(text)
        ]

    def fix(self, text: str) -> str:
        if self._elsewhere:
            return text
        for _, _, at, added, writable in reversed(self._missing(text)):
            if writable:
                text = text[:at] + added + text[at:]
        return text


def _closing_paren(text: str, start: int) -> int | None:
    depth, quote, i = 0, "", start
    while i < len(text):
        char = text[i]
        if quote:
            if char == "\\":
                i += 1
            elif char == quote:
                quote = ""
        elif char in "'\"":
            quote = char
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


def _siblings(text: str, start: int, indent: str) -> dict[str, str]:
    """The keys of the same YAML block as the line at `start`, with their plain value."""
    before, after = text[:start].splitlines(), text[start:].splitlines()
    found: dict[str, str] = {}
    for lines in (reversed(before), after):
        for line in lines:
            content = line.strip()
            if not content or content.startswith("#"):
                continue
            depth = line[: len(line) - len(line.lstrip())]
            if len(depth) < len(indent):
                break
            if depth == indent and (key := re.match(r"(\+?\w+):\s*['\"]?([\w+]*)", content)):
                found[key.group(1)] = key.group(2)
    return found


def sets_a_strategy(project_dir: Path) -> bool:
    """Whether a .yml file of the project gives a strategy: it may apply to any model."""
    files = [project_dir / "dbt_project.yml", *(project_dir / "models").rglob("*.y*ml")]
    return any("incremental_strategy" in f.read_text(encoding="utf-8") for f in files if f.is_file())
