"""Rule base classes — each Rule is the single source of truth for finding AND
fixing one non-portable pattern. `analyze` only calls `find()`; `fix` calls
`find()` (to report) then `fix()` (to rewrite). Register a new pattern by adding
one Rule instance/builder to rules.py — no other code needs to change.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import Callable

from scripts.cross_database_portability.constants import SUPPORT_NATIVE
from scripts.cross_database_portability.findings import Match
from scripts.cross_database_portability.text_helpers import find_concat_calls, format_concat_arg

# Jinja comment block (`{# ... #}` / `{#- ... -#}`) — content in here is prose
# documentation, not live SQL/Jinja, but a rule's regex can't tell the
# difference (e.g. backtick-quoted words in a docstring look identical to a
# BigQuery backtick-quoted identifier to BACKTICK_IDENTIFIER_RULE). Confirmed
# this actually corrupted a real file: `fix --yes` on macros/export_to_parquet.sql
# rewrote backtick-quoted prose (`` `MicrobatchModelRunner` ``, `` `GLOBAL_FLAGS` ``,
# even the literal word `False`) into `{{ adapter.quote('...') }}` calls inside
# its docstring. Every Rule now skips a match whose start position falls
# inside a comment span — enforced once here (RegexRule.find/fix, ConcatRule.
# find/fix), not per-rule, so no future rule can reintroduce the same defect.
JINJA_COMMENT_PATTERN = re.compile(r"\{#-?.*?-?#\}", re.DOTALL)


def _comment_spans(text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in JINJA_COMMENT_PATTERN.finditer(text)]


def _inside_spans(pos: int, spans: list[tuple[int, int]]) -> bool:
    return any(start <= pos < end for start, end in spans)


class Rule(ABC):
    support: str = SUPPORT_NATIVE
    fixable: bool = True

    @abstractmethod
    def find(self, text: str) -> list[Match]: ...

    def fix(self, text: str) -> str:
        """Default: not fixable — subclasses that can auto-fix override this."""
        return text


class RegexRule(Rule):
    """A Rule driven by a single regex: one capture -> one finding -> one rewrite.

    Covers every pattern except CONCAT (variable-arity argument list — needs
    paren-aware parsing, see ConcatRule).
    """

    def __init__(
        self,
        pattern: re.Pattern,
        kind: str | Callable[[re.Match], str],
        describe: Callable[[re.Match], str],
        replacement: Callable[[re.Match], str] | None = None,
        support: str = SUPPORT_NATIVE,
        fixable: bool = True,
        idempotent_marker: str | Callable[[re.Match], str] | None = None,
        lookbehind: int = 80,
        already_fixed: Callable[[str, re.Match], bool] | None = None,
    ) -> None:
        self.pattern = pattern
        self._kind = kind
        self.describe = describe
        # Default: swap the whole match for `{{ <macro> }}` — true for cast/dateadd/
        # datediff/current_date. Rules whose fix embeds the macro differently
        # (double-quoted literals, contract data_type, regexp_contains) pass their own.
        self.replacement = replacement or (lambda m: "{{ " + describe(m) + " }}")
        self.support = support
        self.fixable = fixable
        self.idempotent_marker = idempotent_marker
        self.lookbehind = lookbehind
        # Escape hatch for idempotency checks that don't fit the "single marker
        # string in a fixed-size lookbehind window" shape (see
        # DOUBLE_QUOTED_LITERAL_RULE, which has two independent already-fixed
        # sources with different marker text).
        self._already_fixed_override = already_fixed

    def _kind_of(self, m: re.Match) -> str:
        return self._kind(m) if callable(self._kind) else self._kind

    def _already_fixed(self, text: str, m: re.Match) -> bool:
        # `fix` is not a pure "scan once" pass over the original file — regex .sub()
        # replacement text can itself contain a substring that matches the SAME
        # pattern again if `fix` is run a second time on already-fixed output (e.g.
        # the raw double-quoted literal is preserved verbatim inside
        # `dbt.escape_single_quotes("...")`). Rules with an idempotent_marker check a
        # short window of preceding text and no-op if the match already looks
        # rewritten, so `fix --yes` is safe to run more than once on the same file.
        if self._already_fixed_override:
            return self._already_fixed_override(text, m)
        if not self.idempotent_marker:
            return False
        marker = self.idempotent_marker(m) if callable(self.idempotent_marker) else self.idempotent_marker
        return marker in text[max(0, m.start() - self.lookbehind) : m.start()]

    def find(self, text: str) -> list[Match]:
        matches = []
        comment_spans = _comment_spans(text)
        for m in self.pattern.finditer(text):
            if _inside_spans(m.start(), comment_spans):
                continue
            if self.fixable and self._already_fixed(text, m):
                continue
            lineno = text.count("\n", 0, m.start()) + 1
            matches.append(
                Match(
                    line=lineno,
                    snippet=m.group(0),
                    macro=self.describe(m),
                    kind=self._kind_of(m),
                    support=self.support,
                )
            )
        return matches

    def fix(self, text: str) -> str:
        if not self.fixable:
            return text

        comment_spans = _comment_spans(text)

        def _sub(m: re.Match) -> str:
            if _inside_spans(m.start(), comment_spans) or self._already_fixed(text, m):
                return m.group(0)
            return self.replacement(m)

        return self.pattern.sub(_sub, text)


class ConcatRule(Rule):
    """CONCAT(a, b, ...) — unbounded argument list, needs paren/quote-aware splitting
    (a regex can't safely split args that may themselves contain nested calls or
    string literals with commas)."""

    kind = "CONCAT(...)"
    support = SUPPORT_NATIVE
    fixable = True

    def _describe(self, args: list[str]) -> str:
        fields = ", ".join(format_concat_arg(a) for a in args)
        return f"dbt.concat([{fields}])"

    def find(self, text: str) -> list[Match]:
        matches = []
        comment_spans = _comment_spans(text)
        for start, end, args in find_concat_calls(text):
            if _inside_spans(start, comment_spans):
                continue
            lineno = text.count("\n", 0, start) + 1
            matches.append(
                Match(
                    line=lineno,
                    snippet=text[start:end],
                    macro=self._describe(args),
                    kind=self.kind,
                    support=self.support,
                )
            )
        return matches

    def fix(self, text: str) -> str:
        comment_spans = _comment_spans(text)
        calls = [c for c in find_concat_calls(text) if not _inside_spans(c[0], comment_spans)]
        if not calls:
            return text
        # Rewrite back-to-front so earlier spans' character offsets stay valid.
        for start, end, args in sorted(calls, key=lambda c: c[0], reverse=True):
            text = text[:start] + "{{ " + self._describe(args) + " }}" + text[end:]
        return text
