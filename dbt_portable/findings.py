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
