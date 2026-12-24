# dbt-portable

![tests](https://img.shields.io/badge/tests-459%20passing-brightgreen)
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

When a dbt macro does the job, `coexist` uses it, and `migrate` writes the SQL it gives on the
target. `safe_cast(q as int64)` becomes:

```sql
-- coexist
{{ dbt.safe_cast('q', dbt.type_bigint()) }}
-- migrate
try_cast(q as bigint)
```

Run `migrate` once, from the original files: a second run would read the new SQL as the old
dialect.

## Commands

Every command accepts `--project-dir` (default: the current directory), and `--help`.

| Command | What it does |
|---|---|
| `analyze` | Write a report of what isn't portable, as Markdown and JSON. `--out` changes its path |
| `coexist` | Rewrite for the source and every target. Needs `--dry-run` or `--yes` |
| `migrate --target X` | Rewrite for one dialect. Needs `--dry-run` or `--yes` |
| `diff --out F` | Write what `coexist` would change to a Markdown file (`--mode migrate` for the other) |
| `verify` | Fail if the compiled SQL of a dialect changed since `verify --update`. Made for CI |
| `rules list` | List every rule, built-in and yours |
| `doctor` | Check the adapters and profiles |
| `init` | Create `dbt_portable.yml` |
| `dialects list` | List the dialects found in `profiles.yml` |
| `probe-types`, `probe-functions` | Refresh what each adapter renders for dbt's macros. Only needed to force it |

`coexist` and `migrate` write the same report with `--report report.md`, plus the diff of each
file. It works with `--dry-run`.

Every command takes `--model NAME` (`-m`) to work on one model, by name. Repeat it for several:

```bash
dbt-portable migrate --target snowflake --dry-run -m fct_orders --report out/fct_orders.md
```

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

There are two files with the same content: `.md` to read, `.json` for scripts. Both list what is
left to do by hand first, with the reason, then each rewrite before and after. It lists the
models with the lines to do by hand, and gives the share of findings rewritten automatically.

In the JSON, each entry of `findings` has a `status`: `automatic`, `if_it_compiles` (from
`analyze`, which compiles nothing) or `manual`. For example, to make a script fail while work
is left:

```
jq -e '.summary.by_status.manual == 0' report.json
```

`schema_version` changes when a field is renamed or removed.

**Support** says whether it is fixed for you. **Confidence** says how it was checked:

| Confidence | Meaning |
|---|---|
| `run-verified` | Executed, and the value was the one BigQuery gives |
| `emulator-verified` | The same, on an emulator of the warehouse (Snowflake), which can differ from it |
| `compile-verified` | dbt compiles it. The value was not checked |
| `sqlglot-unverified` | Only sqlglot's word for it, or a pattern match |

A rewrite can be right and still depend on the type of a column, which the SQL doesn't show: the
section "Rewritten, but to check" lists them. In the JSON, `evidence` names the engine that
executed each function, and its version.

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

## What was executed

Common BigQuery functions run on BigQuery, then on each engine after conversion, and the values
are compared. A function counts once every one of its cases gives the same values.

| Target | Executed on | Functions proven |
|---|---|---|
| DuckDB | DuckDB 2.0.1 | 162 of 170 |
| Trino (Iceberg) | Trino 484 (Iceberg) | 159 of 170 |
| Postgres | PostgreSQL 17.12 | 157 of 170 |
| ClickHouse | ClickHouse 25.8.33.6 | 155 of 170 |
| Snowflake | fakesnow 0.14.2 (emulator) | 154 of 170 |

`examples/fuel` goes further: a whole project (contract, incremental model, tests) converted with
`migrate`, then with `coexist`, and built on each engine, with the same tables as on BigQuery. The rest stays with
you, mostly JSON written back to text, `TIME` on ClickHouse, `BYTES` and `BIGNUMERIC`.

## Limits

- This evidence is about BigQuery as the source. From another dialect, rewrites are compiled, not run.
- Snowflake was only executed on an emulator (fakesnow), never on a real account.
- SQL held in a Jinja string is reported, never rewritten.
- `verify` needs a connection if your models query the warehouse while compiling.
- Some rules only exist from BigQuery to DuckDB, such as the check of decimal contracts.
  Two of them, for missing seed types and source locations, hold values of the project this
  tool started in, and do nothing elsewhere.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). CI checks every pull request; the badges above are
updated by hand.
