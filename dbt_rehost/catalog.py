"""Types of the columns, from the `target/catalog.json` that `dbt docs generate` writes."""

from __future__ import annotations

import json
from pathlib import Path

from sqlglot import exp
from sqlglot.errors import SqlglotError

_KINDS: tuple[tuple[str, set[exp.DType]], ...] = (
    ("int64", exp.DataType.INTEGER_TYPES),
    ("float64", {exp.DType.FLOAT, exp.DType.DOUBLE}),
    ("bool", {exp.DType.BOOLEAN}),
    ("string", exp.DataType.TEXT_TYPES),
    ("date", {exp.DType.DATE, exp.DType.DATE32}),
    ("timestamp", exp.DataType.TEMPORAL_TYPES - {exp.DType.DATE, exp.DType.DATE32}),
)


def kind(type_name: str, dialect: str) -> str | None:
    """`int64`, `numeric`, `date`..., or None for what the cases don't cover."""
    if type_name.upper() == "FIXED":  # Snowflake's connector, for any NUMBER: the decimals are lost
        return None
    try:
        found = exp.DataType.build(type_name, dialect=dialect)
    except (SqlglotError, ValueError):
        return None
    if found.this == exp.DType.DECIMAL:
        scale = found.expressions[1].name if len(found.expressions) > 1 else None
        return "int64" if scale == "0" else "numeric"
    return next((name for name, types in _KINDS if found.this in types), None)


def column_types(project_dir: Path, dialect: str) -> dict[str, str]:
    """Lower-case name -> kind, for the names that have the same one everywhere."""
    path = project_dir / "target" / "catalog.json"
    if not path.exists():
        return {}
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    kinds: dict[str, set[str | None]] = {}
    for tables in (document.get("nodes", {}), document.get("sources", {})):
        for table in tables.values():
            for name, column in table.get("columns", {}).items():
                kinds.setdefault(name.lower(), set()).add(kind(str(column.get("type", "")), dialect))
    return {name: only for name, found in kinds.items() if len(found) == 1 and (only := next(iter(found)))}
