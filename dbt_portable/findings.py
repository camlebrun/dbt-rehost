from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from dbt_portable.constants import CONFIDENCE_SQLGLOT, SUPPORT_NATIVE


@dataclass(frozen=True)
class Finding:
    file: Path
    line: int
    kind: str
    snippet: str
    macro: str
    #: Can it be fixed, and how. Says nothing about how sure we are: see `confidence`.
    support: str = SUPPORT_NATIVE
    confidence: str = CONFIDENCE_SQLGLOT
    #: Name of the rule that found it, as in `rules list`.
    rule: str = ""
    #: The targets that need another version. Empty when the rule doesn't tell them apart.
    dialects: tuple[str, ...] = ()
    #: 1-based; 0 when only the line is known.
    column: int = 0
    end_line: int = 0


@dataclass(frozen=True)
class Match:
    """A match, before the enclosing file is known (Scanner adds it)."""

    line: int
    snippet: str
    macro: str
    kind: str
    support: str
    confidence: str = CONFIDENCE_SQLGLOT
    start: int = -1
    end: int = -1
    dialects: tuple[str, ...] = ()
