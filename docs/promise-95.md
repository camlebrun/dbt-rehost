# The 95 % promise

With `migrate`, in 30 directions, at least 95 % of the cases measured need nothing by hand, and give the same values. The rest is
reported, with the reason. The rates of each direction are below.

## What is counted

| Direction | Unit | Right means |
|---|---|---|
| From BigQuery to the five engines | a function of `conformance/cases.yml` | every one of its cases gave BigQuery's values |
| From the five engines to BigQuery | the same cases as between them, executed on a real project | it gave the source's values |
| Between the five engines | a case: the SQL this tool writes, then the SQL people write (`conformance/natural.yml`) | it gave the source's values |

A case is not right when it is left by hand, refused by the target, or gives another value. The last one is never accepted, whatever
the rate is.

## The rates

### From BigQuery

A function counts once every one of its cases gives BigQuery's values.

| Target | Executed on | Functions proven |
|---|---|---|
| DuckDB | DuckDB 2.0.1 | 236 of 241 |
| Trino (Iceberg) | Trino 484 (Iceberg) | 235 of 241 |
| Postgres | PostgreSQL 17.12 | 236 of 241 |
| ClickHouse | ClickHouse 25.8.33.6 | 230 of 241 |
| Snowflake | fakesnow 0.14.2 (emulator) | 229 of 241 |

### Between the other five dialects

Each cell is the share, in %, that is right without hand work: on the SQL this tool writes, then on the SQL people
write there.

With the [types of the columns](../README.md#types-of-the-columns):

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

## What it doesn't say

- **It is not a rate for your project.** Yours may use other functions. `analyze` and `migrate --report` give its own share.
- Between the five engines, it needs the [types of the columns](../README.md#types-of-the-columns). Without them, more is left to you.
- Snowflake is an emulator, never a real account.
- `coexist` is not covered. Towards BigQuery, no complete project was built.

## To stay above 95 % on your project

1. Build your models on the source, then run `dbt-portable types`: it settles most of what depends on a type.
2. Run `migrate --dry-run --report report.md`, and read what is left by hand first.
3. For a function that comes back often, [register a strategy](../README.md#add-your-own-rules): it is applied everywhere.
4. Run your dbt tests on both sides. The tool never compares your data.

## To keep the promise in this repository

1. A function without a case is reported. To have it written, add its case, with a NULL next to a value and the edges where engines
   differ.
2. If the macro and sqlglot are both wrong, write a rule in `dbt_portable/dialects/`.
3. Run the campaigns, in the order given in [CONTRIBUTING.md](../CONTRIBUTING.md#add-a-function-or-a-dialect).
4. Under 95 %, prove another function. Never remove a case, and never accept a value that differs.

Tests fail when a direction goes under 95 %, when a value is wrong, when a rule changed since it was executed, or when the README
doesn't give the rates measured. `sqlglot` is fixed to the version measured: another one writes other SQL.

The queries under `edges` in `conformance/natural.yml` are not part of the rates: their values are on the edge of a
rounding, chosen to fail. Their rule is stricter: each gives the source's values, or the report says to check it.
