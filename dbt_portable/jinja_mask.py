"""Hide Jinja from sqlglot, which doesn't know it and silently corrupts it.

Every `{{ ... }}`/`{% ... %}` block becomes a bare identifier, every `{# ... #}`
becomes a SQL comment, and `restore` puts the original text back.
"""

from __future__ import annotations

import re
from bisect import bisect_right

JINJA_COMMENT_PATTERN = re.compile(r"\{#.*?#\}", re.DOTALL)
JINJA_STRING = r"""'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*\""""
_DICT = rf"\{{(?:{JINJA_STRING}|\{{(?:{JINJA_STRING}|[^'\"{{}}])*\}}|[^'\"{{}}])*\}}"
#: `{{ ... }}` or `{% ... %}`. A string or a dict in it can hold `}}`: `config(post_hook="... {{ this }} ...")`.
#: The last two are for a quote that is never closed.
JINJA_PATTERN = re.compile(
    rf"\{{\{{(?:{JINJA_STRING}|{_DICT}|[^'\"{{}}])*\}}\}}"
    rf"|\{{%(?:{JINJA_STRING}|{_DICT}|[^'\"{{}}%]|%(?!\}}))*%\}}"
    r"|\{\{.*?\}\}|\{%.*?%\}",
    re.DOTALL,
)
_BLOCK_PATTERN = re.compile(rf"\{{#.*?#\}}|{JINJA_PATTERN.pattern}", re.DOTALL)
_CONTROL_PATTERN = re.compile(r"\{%-?\s*(?P<word>if|endif)\b(?P<rest>.*?)%\}", re.DOTALL)
_TARGET_CHECK = re.compile(r"\btarget\s*\.\s*(?:type|name)\b")
_PLACEHOLDER_PATTERN = re.compile(r"__jinja_(\d+)__")
_COMMENT_PLACEHOLDER_PATTERN = re.compile(r"/\*\s*__jinjacomment_(\d+)__\s*\*/")

PLACEHOLDER_PREFIX = "__jinja_"


class MaskedSql:
    """`text` is safe to hand to sqlglot; offsets map back to the original."""

    def __init__(self, original: str) -> None:
        self.original = original
        self._stash: list[str] = []
        self._comments: list[str] = []
        self._masked_starts = [0]
        self._original_starts = [0]
        parts: list[str] = []
        length = cursor = 0
        for m in _BLOCK_PATTERN.finditer(original):
            before = original[cursor : m.start()]
            if m.group(0).startswith("{#"):
                self._comments.append(m.group(0))
                replacement = f"/*__jinjacomment_{len(self._comments) - 1}__*/"
            else:
                replacement = self.stash(m.group(0))
            parts += [before, replacement]
            for masked, source in (
                (length + len(before), m.start()),
                (length + len(before) + len(replacement), m.end()),
            ):
                self._masked_starts.append(masked)
                self._original_starts.append(source)
            length += len(before) + len(replacement)
            cursor = m.end()
        self.text = "".join([*parts, original[cursor:]])

    def stash(self, text: str) -> str:
        """Placeholder identifier standing for `text` until `restore`."""
        self._stash.append(text)
        return f"{PLACEHOLDER_PREFIX}{len(self._stash) - 1}__"

    def restore(self, sql: str) -> str:
        # A stashed fragment can itself hold placeholders, hence the recursion.
        sql = _PLACEHOLDER_PATTERN.sub(lambda m: self.restore(self._stash[int(m.group(1))]), sql)
        return self.restore_comments(sql)

    def restore_comments(self, sql: str) -> str:
        return _COMMENT_PLACEHOLDER_PATTERN.sub(lambda m: self._comments[int(m.group(1))], sql)

    @staticmethod
    def drop_comments(sql: str) -> str:
        return _COMMENT_PLACEHOLDER_PATTERN.sub("", sql)

    def original_offset(self, masked_offset: int) -> int:
        i = bisect_right(self._masked_starts, masked_offset) - 1
        return self._original_starts[i] + masked_offset - self._masked_starts[i]

    def masked_offset(self, original_offset: int) -> int:
        """Where the start or the end of a Jinja block went."""
        i = bisect_right(self._original_starts, original_offset) - 1
        return self._masked_starts[i] + original_offset - self._original_starts[i]


def comment_spans(text: str) -> list[tuple[int, int]]:
    return [m.span() for m in JINJA_COMMENT_PATTERN.finditer(text)]


def target_guarded_spans(text: str) -> list[tuple[int, int]]:
    """Spans of every `{% if target.type ... %}...{% endif %}` block. SQL in there
    is already dispatched per adapter, by a previous fix or by the author."""
    spans: list[tuple[int, int]] = []
    open_blocks: list[tuple[int, bool]] = []
    comments = comment_spans(text)
    for m in _CONTROL_PATTERN.finditer(text):
        if inside_spans(m.start(), comments):
            continue
        if m.group("word") == "if":
            open_blocks.append((m.start(), bool(_TARGET_CHECK.search(m.group("rest")))))
        elif open_blocks:
            start, guarded = open_blocks.pop()
            if guarded:
                spans.append((start, m.end()))
    return spans


def inside_spans(pos: int, spans: list[tuple[int, int]]) -> bool:
    return any(start <= pos < end for start, end in spans)
