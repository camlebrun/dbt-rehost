# dbt-portable

![tests](https://img.shields.io/badge/tests-346%20passing-brightgreen)
![coverage](https://img.shields.io/badge/coverage-93%25-brightgreen)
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
dbt-portable rules list                                   # every rule, built-in and yours
```

The source dialect defaults to BigQuery; change it with `--dialect-input`.

`fix --hybrid` and `fix --no-hybrid` are gone: use `coexist` and `migrate`.

What can't be rewritten safely is only reported. For example `safe_cast` is left
alone for Postgres and ClickHouse, where dbt's macro raises on a bad value instead
of returning NULL.

## Add your own rules

List your Python files in `dbt_portable.yml`, at the root of the dbt project:

```yaml
rules:
  - portability_rules.py
```

```python
# portability_rules.py
import re

from sqlglot import exp

from dbt_portable import CONFIDENCE_COMPILE, CONFIDENCE_RUN, RegexRule, register_rule, register_strategy

# A rule finds a pattern, and fixes it if you give a replacement.
register_rule(
    "legacy-schema",
    RegexRule(re.compile(r"legacy_schema"), kind="legacy schema", describe=lambda m: "core", replacement=lambda m: "core"),
    confidence=CONFIDENCE_RUN,
)


# A strategy supplies the SQL for an expression that is reported but not rewritten.
def try_cast(node, target):
    if target == "postgres" and isinstance(node, exp.TryCast):
        return f"my_try_cast({node.this.sql(target)})"
    return None


register_strategy("postgres-try-cast", try_cast, confidence=CONFIDENCE_COMPILE)
```

- `confidence` is mandatory: a tier, or a function returning one per finding. Use
  `CONFIDENCE_RUN` only for what you executed on the warehouse.
- For a rule that only reports, pass `fixable=False, support=SUPPORT_NO_MACRO` to `RegexRule`.
- Your rules run before the built-in ones. A strategy only fills in what they leave to a
  human, and is written once it compiles on every dialect.
- These files are run as Python by `analyze`, `coexist`, `migrate`, `diff` and
  `rules list`: read them before using the tool on a project you don't trust.

dbt-portable never writes macro files into your `macros/`. A shared macro belongs in a
versioned dbt package, installed with `packages.yml` and `dbt deps`.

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
