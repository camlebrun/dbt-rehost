# dbt-rehost

Rewrites the SQL of a dbt project to move it from one warehouse to another: BigQuery, Snowflake, Trino, DuckDB, Postgres and ClickHouse.

It rewrites what it has proven by running it, and **tells you what is left**. It never reads your data.

```sql
-- BigQuery
date_diff(shipped_at, ordered_at, day)
safe_divide(revenue, orders)
split(tags, ',')[safe_offset(0)]

-- written for DuckDB
(date_diff('day', ordered_at::timestamp, shipped_at::timestamp ))
CASE WHEN orders <> 0 THEN revenue / orders ELSE NULL END
STR_SPLIT(tags, ',')[1]
```

## Install

With Python 3.10 or later, in an environment of its own:

```bash
pip install dbt-rehost "dbt-core<2" dbt-bigquery dbt-duckdb
```

Install the adapter of each dialect you use. dbt v2 rejects some of them.

## Quickstart

Your `profiles.yml` needs one output per dialect. Commit your project first, then, from its root:

```bash
dbt-rehost doctor                              # are the adapters and profiles usable?
dbt-rehost migrate --target duckdb --dry-run   # the changes, and what is left
dbt-rehost migrate --target duckdb --yes       # write them
```

From another source than BigQuery, add `--dialect-input postgres` (or another). Then **run your dbt tests on both
sides**: a rewrite that compiles can still return another value.

## How it works

1. Reads `dbt_project.yml` and `profiles.yml`.
2. Asks the source for the types of the columns: names and types, no row. From BigQuery, nothing is asked.
3. Reads the `.sql` and `.yml` files. Jinja is set aside and never changed.
4. For each expression the target reads differently, tries a dbt macro, then sqlglot, then a hand-written rule, then
   yours, and keeps only what was proven by running it.
5. Checks that dbt compiles the rewrites.
6. Shows the diff (`--dry-run`) or writes the files (`--yes`), then asks dbt to read the converted project.
7. Ends with what is left to you.

Run `migrate` once, from the original files.

## What you get

The command ends with what is left to you:

```
⚠ 36 to do by hand
  models/marts/dim_dates.sql:7  TO_CHAR(...)
⚠ 10 to check
  models/marts/fct_orders.sql:15  ROUND(...)
```

- **to do by hand**: nothing was written, you decide.
- **to check**: it was written or kept, and a value can still differ. The reason is given.

`--report report.md` gives all of it, with the diff of each file.

## The 95 % promise

The tool is tested on a list of SQL expressions, each run before and after conversion. In 30 directions, at least 95 %
of them need nothing by hand and give the same value. **It is not a rate for your project**: the example written for
Postgres gets 87.7 %. [Rates and how they are counted](https://github.com/camlebrun/dbt-rehost/blob/main/docs/promise-95.md).

## What it doesn't do

A comparison, or a value rounded in another model, isn't detected. Snowflake was only run on an emulator.
[All the limits](https://github.com/camlebrun/dbt-rehost/blob/main/docs/limits.md).

## `coexist` or `migrate`?

| | `migrate` | `coexist` |
|---|---|---|
| The files then run on | the target only | the source and every target |
| When | you leave a warehouse | you develop on one and run on another |

## Commands

| Command | What it does |
|---|---|
| `migrate --target X` | Rewrite for one dialect. `--dry-run` or `--yes` |
| `coexist` | Rewrite for the source and the targets. `--rewrite-qualify` includes `QUALIFY` |
| `analyze` | Report what isn't portable, without changing anything |
| `diff --out F` | Write the changes to a Markdown file |
| `types` | Read the types of the columns, [see below](#types-of-the-columns) |
| `verify` | Fail if the compiled SQL changed since `verify --update`, for CI |
| `rules list`, `doctor`, `init`, `dialects list` | List the rules, check the setup, create `dbt_rehost.yml` |

`--model NAME` (`-m`) works on one model. `--help` gives the options of each command.

## Types of the columns

Some rewrites depend on a type: a date and a timestamp aren't truncated the same way. `migrate`, `coexist`, `diff` and
`analyze` ask the source for them, so **build your models there first**.

- Asked with queries that return no row. From BigQuery, nothing is asked.
- Written to `.dbt_rehost/types.json` with `--yes`: names and types, never data.
- A type that can't be known is left unknown, and the line is left to you.
- `--no-types` stays offline.

## Configuration

`dbt_rehost.yml` is optional, except for Trino:

```yaml
connectors:
  trino: iceberg              # required for Trino: types depend on it
rules:
  - portability_rules.py      # your own rules
```

## Reading the report

The `.md` is for people, the `.json` for scripts: what is left by hand first, then each rewrite. To fail a script while
work is left:

```bash
jq -e '.summary.by_status.manual == 0' report.json
```

**Confidence** says how a rewrite was checked: `run-verified` (executed, same value), `emulator-verified` (the same on
an emulator), `compile-verified` (dbt compiles it), `sqlglot-unverified` (not checked).

## Add your own rules

List your Python files in `dbt_rehost.yml`, at the root of the dbt project:

```yaml
rules:
  - portability_rules.py
```

```python
# portability_rules.py
import re

from sqlglot import exp

from dbt_rehost import CONFIDENCE_COMPILE, CONFIDENCE_RUN, RegexRule, register_rule, register_strategy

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

# What is true of your project only belongs here too: where a source of yours is read on DuckDB, for example.
register_rule(
    "orders-on-duckdb",
    RegexRule(
        re.compile(r"^(?P<indent> *)identifier: orders$", re.MULTILINE),
        kind="source read from files",
        describe=lambda m: "external_location",
        replacement=lambda m: (
            f"{m[0]}\n{m['indent']}meta:\n{m['indent']}  external_location: \"read_parquet('data/orders/*.parquet')\""
        ),
    ),
    confidence=CONFIDENCE_RUN,
)
```

- `confidence` is mandatory: a tier, or a function returning one per finding. Use
  `CONFIDENCE_RUN` only for what you executed on the warehouse.
- For a rule that only reports, pass `fixable=False, support=SUPPORT_NO_MACRO` to `RegexRule`.
- Your rules run before the built-in ones. A strategy only fills in what they leave to a
  human, and is written once it compiles on every dialect.
- These files are run as Python by `analyze`, `coexist`, `migrate`, `diff` and
  `rules list`: read them before using the tool on a project you don't trust.

dbt-rehost never writes macro files into your `macros/`: [here is why](https://github.com/camlebrun/dbt-rehost/blob/main/docs/custom-macros.md).

## More

- [Why wasn't this fixed?](https://github.com/camlebrun/dbt-rehost/blob/main/docs/arbitration.md): how a rewrite is chosen.
- [Architecture](https://github.com/camlebrun/dbt-rehost/blob/main/docs/architecture.md), [what was tested](https://github.com/camlebrun/dbt-rehost/blob/main/docs/verification.md), [decisions](https://github.com/camlebrun/dbt-rehost/blob/main/docs/adr/).
- [Contributing](https://github.com/camlebrun/dbt-rehost/blob/main/CONTRIBUTING.md).
