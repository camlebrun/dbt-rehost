from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from scripts.cross_database_portability.constants import SUPPORT_NATIVE


@dataclass(frozen=True)
class Finding:
    file: Path
    line: int
    kind: str
    snippet: str
    macro: str
    support: str = SUPPORT_NATIVE


@dataclass(frozen=True)
class Match:
    """A Rule match, before the enclosing file is known (Scanner adds it)."""

    line: int
    snippet: str
    macro: str
    kind: str
    support: str
