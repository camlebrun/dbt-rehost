"""Resolves BigQuery<->target-dialect literal types by compiling, never by a
hand-authored mapping table — see
openspec/changes/duckdb-contract-type-portability/adr-type-mapping-strategy.md.

Cache/compile machinery lives in probe_base.py (shared with function_probe.py).
`_adapter_version` is re-exported here since it moved from this module to
probe_base.py and other modules still import it from here.
"""

from __future__ import annotations

import re
from pathlib import Path

from sqlglot import exp

from dbt_portable.constants import (
    CAST_TYPE_CANDIDATES,
    CONFIDENCE_SQLGLOT,
    DECIMAL_KEEPS_FRACTION,
    TYPE_MAP_CACHE_PATH,
)
from dbt_portable.probe_base import Prober, _adapter_version, compile_probe
from dbt_portable.project import ProjectConfig

__all__ = ["TypeProber", "_adapter_version"]


class TypeProber(Prober):
    """Resolves abstract type names -> a dialect's actual literal type by running
    `dbt compile --target <dialect>` (dbt Core, no `dbt run`/`dbt show`, no
    warehouse connection) on a throwaway probe model and reading the rendered
    literal out of the compiled SQL. Never a hand-typed guess on either side of a
    mapping: resolving a BigQuery<->target pair means two separate probe runs (one
    per dialect), not one run plus an assumed literal for the other side.
    """

    PROBE_MODEL_NAME = "_probe_type_map"
    result_key = "types"

    def __init__(self, config: ProjectConfig, cache_path: Path = TYPE_MAP_CACHE_PATH) -> None:
        super().__init__(config, cache_path)

    def _probe(self, dialect: str) -> dict[str, str]:
        columns = ",\n    ".join(
            f"cast(1 as {{{{ {expr} }}}}) as {name}_col" for name, expr in CAST_TYPE_CANDIDATES.items()
        )
        compiled_sql = compile_probe(
            self.config, self.PROBE_MODEL_NAME, f"select\n    {columns}\n", dialect, error_label="types"
        )

        types: dict[str, str] = {}
        for name in CAST_TYPE_CANDIDATES:
            m = re.search(rf"cast\(1 as (?P<type>.+?)\) as {name}_col", compiled_sql, re.IGNORECASE)
            if not m:
                raise RuntimeError(f"Could not find probed type for '{name}' in compiled output for {dialect}")
            types[name] = m.group("type").strip()
        if dialect not in DECIMAL_KEEPS_FRACTION:
            types["float64"] = exp.DataType.build("double", nullable=False).sql(dialect)
        return types

    def _initial_confidence(self, dialect: str, name: str) -> str:
        # The one literal sqlglot provides rather than a compile.
        if name == "float64" and dialect not in DECIMAL_KEEPS_FRACTION:
            return CONFIDENCE_SQLGLOT
        return super()._initial_confidence(dialect, name)
