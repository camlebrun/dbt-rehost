"""Rule base classes — each Rule is the single source of truth for finding AND
fixing one non-portable pattern. `analyze` only calls `find()`; `fix` calls
`find()` (to report) then `fix()` (to rewrite). Register a new pattern by adding
one Rule instance/builder to rules.py — no other code needs to change.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections.abc import Callable

from dbt_portable.constants import CONFIDENCE_COMPILE, SUPPORT_NATIVE
from dbt_portable.findings import Match
from dbt_portable.jinja_mask import comment_spans, inside_spans, target_guarded_spans
from dbt_portable.text_helpers import find_concat_calls, format_concat_arg

# Neither Jinja comments nor SQL already dispatched on `target.type` are ever
# matched. A docstring's backticked words look exactly like BigQuery identifiers
# (`fix` once corrupted a real macro's docstring that way), and rewriting inside an
# already-fixed block would nest a second ternary. Enforced once here, not per rule,
# so no future rule can reintroduce either defect.


class Rule(ABC):
    support: str = SUPPORT_NATIVE
    confidence: str = CONFIDENCE_COMPILE
    fixable: bool = True
    #: True for the rare rule that repairs the inside of a `target.type` block.
    inside_guard: bool = False

    def _skipped_spans(self, text: str) -> list[tuple[int, int]]:
        return comment_spans(text) + ([] if self.inside_guard else target_guarded_spans(text))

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
        confidence: str = CONFIDENCE_COMPILE,
        applies: Callable[[re.Match], bool] | None = None,
        inside_guard: bool = False,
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
        self.confidence = confidence
        # Condition a regex can't express: no match at all when it says no.
        self._applies = applies
        self.inside_guard = inside_guard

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
        skipped = self._skipped_spans(text)
        for m in self.pattern.finditer(text):
            if inside_spans(m.start(), skipped):
                continue
            if self._applies and not self._applies(m):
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
                    confidence=self.confidence,
                    start=m.start(),
                    end=m.end(),
                )
            )
        return matches

    def fix(self, text: str) -> str:
        if not self.fixable:
            return text

        skipped = self._skipped_spans(text)

        def _sub(m: re.Match) -> str:
            if inside_spans(m.start(), skipped) or self._already_fixed(text, m):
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
        skipped = self._skipped_spans(text)
        for start, end, args in find_concat_calls(text):
            if inside_spans(start, skipped):
                continue
            lineno = text.count("\n", 0, start) + 1
            matches.append(
                Match(
                    line=lineno,
                    snippet=text[start:end],
                    macro=self._describe(args),
                    kind=self.kind,
                    support=self.support,
                    confidence=self.confidence,
                    start=start,
                    end=end,
                )
            )
        return matches

    def fix(self, text: str) -> str:
        skipped = self._skipped_spans(text)
        calls = [c for c in find_concat_calls(text) if not inside_spans(c[0], skipped)]
        if not calls:
            return text
        # Rewrite back-to-front so earlier spans' character offsets stay valid.
        for start, end, args in sorted(calls, key=lambda c: c[0], reverse=True):
            text = text[:start] + "{{ " + self._describe(args) + " }}" + text[end:]
        return text
