# dbt-portable

![tests](https://img.shields.io/badge/tests-138%20passing-brightgreen)
![coverage](https://img.shields.io/badge/coverage-89%25-brightgreen)
![lint](https://img.shields.io/badge/lint-ruff-brightgreen)
![type--check](https://img.shields.io/badge/type--check-mypy-brightgreen)
![security](https://img.shields.io/badge/security-bandit-brightgreen)

Audits and fixes dbt SQL/YAML that isn't portable across warehouse dialects
(BigQuery, Snowflake, Trino, DuckDB, Postgres, ClickHouse, and any other dialect
supported by both `sqlglot` and your installed dbt adapter).

Non-portable expressions are resolved in a strict order: a native dbt
cross-database macro, verified via compiled output; failing that, a
`sqlglot` transpile, verified by compiling and diffing both dialects;
failing that, a manually-authored, empirically-verified fallback. Every
finding carries an explicit confidence tier (`run-verified` /
`compile-verified` / `sqlglot-unverified`) so "compiles" is never confused
with "verified correct."

## Install

```
pip install -e .
```

## Usage

```
dbt-portable analyze
dbt-portable fix --target duckdb --dry-run
dbt-portable probe-types
dbt-portable probe-functions
```

This package is under active rearchitecture (see `openspec/changes/`); the
command surface and configuration model are still expanding.

## Testing

The badges above reflect the last local run, not a live CI status — GitHub
Actions workflows are tracked separately under the `governance-ci` OpenSpec
change and aren't wired up yet. Run the same checks locally:

```
pip install -e ".[dev]"
pytest -q --cov=dbt_portable --cov-report=term-missing   # tests + coverage gate (80%)
ruff check dbt_portable tests                             # lint
mypy dbt_portable                                          # type-check
bandit -r dbt_portable                                     # security static analysis
pip-audit                                                   # dependency vulnerabilities
```
