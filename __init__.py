"""Audit and fix BigQuery-only SQL/YAML that isn't portable to other dbt adapters.

Package entry point: `python -m scripts.cross_database_portability` or
`uv run python -m scripts.cross_database_portability`. See `cli.py` for the
`analyze` / `fix` / `probe-types` subcommands.
"""

from scripts.cross_database_portability.cli import main

__all__ = ["main"]
