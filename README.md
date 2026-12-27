# dbt-portable

![tests](https://img.shields.io/badge/tests-1281%20passing-brightgreen)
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

Use an environment of its own: the version of `sqlglot` is fixed, because another one writes other SQL.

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

`QUALIFY` doesn't exist on Postgres and Trino. `migrate` writes a subquery instead. `coexist` leaves it to you, unless you add
`--rewrite-qualify`: the source then runs the subquery too, one text for every dialect. It is longer to read, and it changes
SQL that works, so look at `--dry-run` first. It gave the same rows on the source and on the five engines.

Run `migrate` once, from the original files: a second run would read the new SQL as the old
dialect.

## Commands

Every command accepts `--project-dir` (default: the current directory), and `--help`.

| Command | What it does |
|---|---|
| `analyze` | Write a report of what isn't portable, as Markdown and JSON. `--out` changes its path |
| `coexist` | Rewrite for the source and every target. Needs `--dry-run` or `--yes`. `--rewrite-qualify` includes `QUALIFY` |
| `migrate --target X` | Rewrite for one dialect. Needs `--dry-run` or `--yes` |
| `diff --out F` | Write what `coexist` would change to a Markdown file (`--mode migrate` for the other) |
| `types` | Read the types of the columns in the source database. Fewer lines are left to you: [see below](#types-of-the-columns) |
| `verify` | Fail if the compiled SQL of a dialect changed since `verify --update`. Made for CI |
| `rules list` | List every rule, built-in and yours |
| `doctor` | Check the adapters and profiles |
| `init` | Create `dbt_portable.yml` |
| `dialects list` | List the dialects found in `profiles.yml` |
| `probe-types`, `probe-functions` | Refresh what each adapter renders for dbt's macros. Only needed to force it |

`coexist`, `migrate` and `diff` end by saying how many findings are left to do by hand and how many are to check, with
the first ones as `file:line`.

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
models with the lines to do by hand, and gives two shares: the findings rewritten automatically, and the SQL
expressions with nothing to do by hand, those that needed nothing included.

In the JSON, each entry of `findings` has a `status`: `automatic`, `if_it_compiles` (from
`analyze`, which compiles nothing) or `manual`. For example, to make a script fail while work
is left:

```
jq -e '.summary.by_status.manual == 0' report.json
```

`schema_version` changes when a field is renamed or removed.

`migrate` also asks dbt to read the converted project on the target, without a connection. When dbt refuses, for
example because one of your macros has no branch for that engine, the files are converted all the same, and the
section "Before `dbt build`" gives dbt's message (`dbt_on_target` in the JSON). dbt stops at its first error: fix it,
then run `migrate` again to see the next one. It isn't counted in the share rewritten automatically.

**Support** says whether it is fixed for you. **Confidence** says how it was checked:

| Confidence | Meaning |
|---|---|
| `run-verified` | Executed, and the value was the one BigQuery gives |
| `emulator-verified` | The same, on an emulator of the warehouse (Snowflake), which can differ from it |
| `compile-verified` | dbt compiles it. The value was not checked |
| `sqlglot-unverified` | Only sqlglot's word for it, or a pattern match |

A rewrite can be right and still depend on what the SQL doesn't show, such as the type of a column, or the row that
`QUALIFY row_number() ... = 1` keeps when several are equal: the section "Rewritten, but to check" lists them. In the JSON, `evidence` names the engine that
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

dbt-portable never writes macro files into your `macros/`: [here is why](docs/custom-macros.md).

## What was executed

Common BigQuery functions run on BigQuery, then on each engine after conversion, and the values
are compared. A function counts once every one of its cases gives the same values.

| Target | Executed on | Functions proven |
|---|---|---|
| DuckDB | DuckDB 2.0.1 | 236 of 241 |
| Trino (Iceberg) | Trino 484 (Iceberg) | 235 of 241 |
| Postgres | PostgreSQL 17.12 | 236 of 241 |
| ClickHouse | ClickHouse 25.8.33.6 | 230 of 241 |
| Snowflake | fakesnow 0.14.2 (emulator) | 229 of 241 |

`examples/fuel` goes further: a whole project (contract, incremental model, tests) converted with
`migrate` and built on each engine, with the same tables as on BigQuery. `coexist --rewrite-qualify` gives the same tables on DuckDB,
Postgres, ClickHouse and Trino. The rest stays with you, mostly JSON written back to text, `TIME` on ClickHouse, `BYTES` and `BIGNUMERIC`.

[What was tested before each merge](docs/verification.md), and what wasn't.
[How the tool works](docs/architecture.md), as C4 diagrams.

## The 95 % promise

In 30 directions, at least 95 % **of the cases measured** need nothing by hand, and the rest is reported with the reason.
Your project may use other functions: the ones that were never executed are left to you, and the report says so.

| From | To | Proven on | Needs |
|---|---|---|---|
| BigQuery | ClickHouse, DuckDB, Postgres, Snowflake, Trino | the functions above, and a whole project, `examples/fuel` | nothing |
| ClickHouse, DuckDB, Postgres, Snowflake, Trino | each other | the cases below | [the types of the columns](#types-of-the-columns) |
| ClickHouse, DuckDB, Postgres, Snowflake, Trino | BigQuery | the same cases, on a real BigQuery project | the types of the columns |

A test fails when one of them goes under 95 %. What the promise doesn't cover:

- `coexist`.
- **A complete project towards BigQuery**: the cases were executed there, no project was built.
- **Snowflake is an emulator** (fakesnow), never a real account.
- Settings and SQL in a Jinja string, such as an incremental strategy: they are listed apart, and yours to decide.
- Your data. The tool never compares it: run your dbt tests on both sides.
- **A division that is cut.** DuckDB, Snowflake's emulator and ClickHouse don't divide decimals as BigQuery, Postgres
  and Trino do. When `round`, `floor`, `ceil` or an integer cast holds a division or an average, and one side is among
  them, the report asks you to check it. A comparison, or a value rounded in another model, isn't detected.
- **Lost decimals.** ClickHouse drops decimals of a division (`2.00 / 3` is 0.66), and Trino rounds the average of a
  decimal to the decimals of the column. The report asks you to check both.
- **Operators** are checked from Postgres only, such as `#>>` or `@>`. Those of the other sources weren't measured.
- **Values on the edge of a rounding** are not part of the rates. They are tested apart: each is right, or the report
  says to check it.

For your own project, `analyze` and `migrate --report` give the share of SQL expressions with nothing to do by hand. To raise it:
build your models on the source first, so that the types are known, then register a strategy for what comes back often.

[How it is counted, and how it is kept](docs/promise-95.md).

## From another source than BigQuery

The 20 pairs between the five other dialects are executed too: the SQL runs on the source, is
converted, then runs on the target, and the values are compared. Each cell gives the share, in %,
that is right without hand work: on the SQL this tool writes, then on the SQL people write there.

With the [types of the columns](#types-of-the-columns):

| From \ to | ClickHouse | DuckDB | Postgres | Snowflake | Trino |
|---|---|---|---|---|---|
| ClickHouse | – | 98.9 / 95.7 | 99.2 / 95.7 | 97.5 / 95.7 | 97.5 / 95.7 |
| DuckDB | 96.8 / 98.3 | – | 99.6 / 98.3 | 97.5 / 99.1 | 98.2 / 96.7 |
| Postgres | 97.2 / 95.7 | 98.9 / 97.4 | – | 96.5 / 95.7 | 97.5 / 96.6 |
| Snowflake | 97.8 / 96.5 | 100.0 / 99.1 | 99.6 / 97.4 | – | 98.5 / 96.5 |
| Trino | 96.5 / 95.7 | 99.3 / 97.4 | 99.3 / 95.7 | 97.2 / 96.6 | – |

Without them, more is left to you:

| From \ to | ClickHouse | DuckDB | Postgres | Snowflake | Trino |
|---|---|---|---|---|---|
| ClickHouse | – | 83.0 / 88.9 | 83.4 / 88.9 | 77.4 / 88.1 | 84.8 / 90.6 |
| DuckDB | 86.2 / 92.6 | – | 89.3 / 95.0 | 86.8 / 92.6 | 85.8 / 90.1 |
| Postgres | 81.7 / 88.9 | 90.3 / 91.5 | – | 87.2 / 88.1 | 83.1 / 89.8 |
| Snowflake | 80.5 / 94.0 | 86.9 / 96.5 | 85.8 / 94.0 | – | 83.0 / 95.7 |
| Trino | 84.6 / 87.3 | 86.7 / 84.8 | 86.4 / 86.5 | 86.7 / 86.5 | – |

`migrate` also writes `QUALIFY` as a subquery for Postgres and Trino, from BigQuery, ClickHouse, DuckDB and Snowflake: 14 whole
queries give the same rows in each direction. The shapes it can't prove are reported, with the reason.

No case returned another value without being reported. That is about the cases measured, with a
tolerance of one millionth: `n / 3.0` has 6 decimals on Trino and 16 on Postgres.

Between these five dialects, a function that was never executed for the pair is reported and left
as it is: `never executed from duckdb to postgres`. Adding a case to `conformance/natural.yml`, and
measuring it, is enough for it to be written.

### Types of the columns

Many rewrites depend on a type: `date_trunc('month', d)` isn't written the same for a date and a timestamp.
`migrate`, `coexist`, `diff` and `analyze` ask the source database for them, so do it while your models are still
built there:

```bash
dbt-portable migrate --dialect-input postgres --target clickhouse --dry-run
```

`--dialect-input` is the dialect the project is written in **today** (default: `bigquery`), not the one you go to.

- **What is asked**: the types of the inputs, the CTEs and the result of each model, with queries that return no row. On
  Snowflake, it may wake a warehouse up. From BigQuery, nothing is asked: its rewrites don't use these types.
- **When**: only for the models that have no types yet, or that changed since. When all are known, no connection is opened.
- **What is written**: with `--yes`, `.dbt_portable/types.json`, with names of columns and their types, never data: look
  at it before you commit it. With `--dry-run`, `diff` and `analyze`, nothing.
- **Without an answer**: the command goes on, with the same exit code. The screen and the report say which models have no
  types, and why. It waits 120 seconds, `--types-timeout` changes it.
- **To stay offline**, in a CI for example: `--no-types`. The file is still used when there is one.

To read the types alone, and to see them:

```bash
dbt-portable types --dialect-input duckdb                 # every model
dbt-portable types --dialect-input duckdb -m fct_orders   # one model, with the type of each column
```

A type is **unknown** rather than guessed, and the line is left to you, when:

- a name has two types in the same model, such as a `station_id` read as a text and given back as an integer;
- the model isn't built in the source, or one of its parents;
- the model or one of its macros changed since, and `--no-types` was given;
- the source is Snowflake and the column is a number: the connector doesn't say if it has decimals.

Tried on BigQuery, where it billed 0 byte, DuckDB, Postgres, ClickHouse, Trino and a Snowflake emulator. Without these types,
`target/catalog.json` is used, if `dbt docs generate` wrote one.

What stays with you, even with the types:

| What | From | Why |
|---|---|---|
| A JSON field read as text (`->>`, `JSONExtractString`) | ClickHouse, DuckDB, Postgres, Snowflake | An object, its spaces or `1.50` don't come out the same |
| `left`, `right`, `substring`, without `UTF8` | ClickHouse | They count bytes, and can cut a character in two |
| `n::numeric / 2`, `cast(n as decimal)` | Postgres | The number of decimals differs |
| `initcap` | Postgres to DuckDB and Snowflake | Nothing proven |
| `to_timestamp`, `from_unixtime`, `from_iso8601_timestamp` | Postgres, Trino to ClickHouse and Snowflake | The time zone |
| `dateadd` on a day or a month, `to_char` of a date | Snowflake | Not proven on the emulator |
| `concat`, `date_diff('month', ...)`, `array_join(array_agg(...))` | Trino | NULLs, or months that aren't whole |
| A `TIME` as a result | all, to ClickHouse | Left to you by decision |
| `last_value(a) over (order by b)`, without `rows between ...` | to or from Snowflake | It reads the whole group, the others stop at the current row |
| `regexp_replace(a, b, c)` without `'g'` | DuckDB, Postgres to Snowflake and Trino | It replaces every match there, not the first one |
| `last_value(... ignore nulls)`, `repeat`, `ltrim(s, 'H')`, a cast of an invalid date | depends on the target | Missing or not proven there |

### Converted before this version?

Up to `v1.0.0`, these could give another value without being reported. In a project already converted, look for them:

| SQL | Target |
|---|---|
| `extract(week from d)`, `format_date('%U', d)` | DuckDB, Postgres, Trino |
| `greatest`, `least` with a NULL, `round(f)` of a float | Postgres, ClickHouse |
| `substr(s, 0, n)` | all |
| `first_value`, `last_value` with a NULL, `approx_quantiles` | ClickHouse |
| `last_value` without `rows between ...` | Snowflake |
| `regexp_replace(a, b, c)` without `'g'`, from DuckDB or Postgres | ClickHouse, Snowflake, Trino |

## Limits

- Towards BigQuery, rewrites were executed on the test cases only: no converted project was built there.
- Snowflake was only executed on an emulator (fakesnow), never on a real account.
- SQL held in a Jinja string is reported, never rewritten.
- `verify` needs a connection if your models query the warehouse while compiling.
- Some rules only exist from BigQuery to DuckDB, such as the check of decimal contracts.
  Two of them, for missing seed types and source locations, hold values of the project this
  tool started in, and do nothing elsewhere.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). CI checks every pull request; the badges above are
updated by hand.
