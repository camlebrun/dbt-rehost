# dbt-portable

![tests](https://img.shields.io/badge/tests-355%20passing-brightgreen)
![coverage](https://img.shields.io/badge/coverage-93%25-brightgreen)
![lint](https://img.shields.io/badge/lint-ruff-brightgreen)
![type--check](https://img.shields.io/badge/type--check-mypy-brightgreen)
![security](https://img.shields.io/badge/security-bandit-brightgreen)

Finds the SQL and YAML of a dbt project that only works on one warehouse, and rewrites it
to run on others. It knows BigQuery, Snowflake, Trino, DuckDB, Postgres and ClickHouse, in
any direction.

It only writes what it can back up. Everything else is reported, with the reason.

## Install

In the environment where dbt runs, with Python 3.10 or later:

```
pip install "git+https://github.com/camlebrun/dbt-portable.git"
```

Add `@vX.Y.Z` at the end for a given release. The repository is private: you need access to it.

You also need dbt v1 and the adapter of every dialect you use, for example
`pip install "dbt-core<2" dbt-bigquery dbt-duckdb`. dbt v2 rejects some adapters.

## Quickstart

Your `profiles.yml` needs one output per dialect, in the profile of the project. From the
root of the dbt project:

```
dbt-portable doctor                # are the adapters installed and the profiles usable?
dbt-portable analyze               # what isn't portable? writes docs/cross_database_portability.md
dbt-portable coexist --dry-run     # show the changes, write nothing
dbt-portable coexist --yes         # write them
```

Commit your project first, so that `git diff` shows what was written. Then run your dbt
tests on each warehouse: a rewrite that compiles can still return another value.

The project is assumed to be written for BigQuery. If not, add `--dialect-input snowflake`
(or another) to each command.

### `coexist` or `migrate`?

| | `coexist` | `migrate` |
|---|---|---|
| Result | the same files run on the source and on every target | the files run on the target only |
| When | develop on DuckDB, run on BigQuery | leave a warehouse for good |
| Targets | one or more, by default every other dialect in `profiles.yml` | exactly one, `--target` |

From BigQuery to DuckDB, `if(a, 'x', 'y')` becomes:

```sql
-- coexist
{% if target.type == 'bigquery' %}if(a, 'x', 'y'){% else %}CASE WHEN a THEN 'x' ELSE 'y' END{% endif %}
-- migrate
CASE WHEN a THEN 'x' ELSE 'y' END
```

When a dbt macro does the job, both use it: `date_add(d, interval 1 day)` becomes
`{{ dbt.dateadd('day', 1, 'd') }}`.

## Commands

Every command accepts `--project-dir` (default: the current directory), and `--help`.

| Command | What it does |
|---|---|
| `analyze` | Write a Markdown report of what isn't portable. `--out` changes its path |
| `coexist` | Rewrite for the source and every target. Needs `--dry-run` or `--yes` |
| `migrate --target X` | Rewrite for one dialect. Needs `--dry-run` or `--yes` |
| `diff --out F` | Write what `coexist` would change to a Markdown file (`--mode migrate` for the other) |
| `verify` | Fail if the compiled SQL of a dialect changed since `verify --update`. Made for CI |
| `rules list` | List every rule, built-in and yours |
| `doctor` | Check the adapters and profiles |
| `init` | Create `dbt_portable.yml` |
| `dialects list` | List the dialects found in `profiles.yml` |
| `probe-types`, `probe-functions` | Refresh what each adapter renders for dbt's macros. Only needed to force it |

`analyze`, `coexist`, `migrate` and `diff` take `--dialect-input`, `--target`, and optional
paths to limit them to some files. `verify` keeps its reference in `.dbt_portable/verified`:
commit that folder.

## Configuration

`dbt_portable.yml`, at the root of the dbt project, is optional except for Trino:

```yaml
connectors:
  trino: iceberg              # required for Trino: types depend on it
rules:
  - portability_rules.py      # your own rules, see below
```

`dbt-portable init --force` rewrites this file, `rules:` included.

## Reading the report

**Support** says whether it is fixed for you. **Confidence** says how it was checked:

| Confidence | Meaning |
|---|---|
| `run-verified` | Executed, and the value was right |
| `compile-verified` | dbt compiles it. The value was not checked |
| `sqlglot-unverified` | Only sqlglot's word for it, or a pattern match |

[Why wasn't this fixed?](docs/arbitration.md) explains how a rewrite is chosen, and what
to do with a finding left to you.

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

dbt-portable never writes macro files into your `macros/`: [here is why](docs/custom-macros.md).

## Limits

- Only DuckDB output has been executed. For the other dialects, rewrites are compiled, not run.
- `verify` needs a connection if your models query the warehouse while compiling.
- Some rules only exist from BigQuery to DuckDB, such as the check of decimal contracts.
  Two of them, for missing seed types and source locations, hold values of the project this
  tool started in, and do nothing elsewhere.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). CI checks every pull request; the badges above are
updated by hand.
