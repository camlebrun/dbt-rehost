# dbt-portable

Audits and fixes dbt SQL/YAML that isn't portable across warehouse dialects
(BigQuery, Snowflake, Trino, DuckDB, Postgres, and any other dialect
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
