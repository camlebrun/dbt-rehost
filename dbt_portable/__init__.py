"""Audit and fix BigQuery-only SQL/YAML that isn't portable to other dbt adapters.

Package entry point: `python -m dbt_portable` or
`uv run python -m dbt_portable`. See `cli.py` for the
`analyze` / `fix` / `probe-types` subcommands.
"""

from dbt_portable.cli import main

__all__ = ["main"]
