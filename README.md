# dbt-portable

![tests](https://img.shields.io/badge/tests-305%20passing-brightgreen)
![coverage](https://img.shields.io/badge/coverage-91%25-brightgreen)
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
dbt-portable analyze                                      # report what isn't portable
dbt-portable coexist --dry-run                            # keep every dialect of profiles.yml working
dbt-portable coexist --target duckdb --target trino --yes
dbt-portable migrate --target snowflake --yes             # one-way: drop the source dialect
dbt-portable diff --mode migrate --target snowflake --out report.md
dbt-portable verify --update                              # save the compiled SQL as verified
dbt-portable verify                                       # fail if it changed since (CI)
dbt-portable probe-types
dbt-portable probe-functions
```

The source dialect defaults to BigQuery; change it with `--dialect-input`.

`fix --hybrid` and `fix --no-hybrid` are gone: use `coexist` and `migrate`.

What can't be rewritten safely is only reported. For example `safe_cast` is left
alone for Postgres and ClickHouse, where dbt's macro raises on a bad value instead
of returning NULL.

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
