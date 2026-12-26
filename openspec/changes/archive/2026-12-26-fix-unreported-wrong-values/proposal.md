## Why

An audit of `v1.0.0` (2026-12-24) converted about 60 tricky BigQuery queries and ran them on the engines. Some return
another value, or fail, and the report says nothing. This breaks the first rule of the tool.

| BigQuery | Gives | Converted | On | Said in the report |
|---|---|---|---|---|
| `extract(week from date '2024-01-08')` | 1 | 2 | DuckDB, Postgres, Trino. ClickHouse refuses it | nothing |
| `greatest(7, null)`, `least(7, null)` | NULL | 7 | Postgres, ClickHouse | nothing |
| `substr('hello', 0, 2)` | `he` | `h` | DuckDB, Postgres | `run-verified` |
| `substr('hello', 0, 2)` | `he` | empty | Trino, ClickHouse | nothing on Trino, automatic on ClickHouse |
| `format_date('%U', date '2024-01-08')` | `01` | `02` | Postgres. Trino refuses it | automatic, `sqlglot-unverified` |
| `7 in unnest([7, 8])` | true | refused | DuckDB, Postgres, Trino | nothing |

BigQuery's values came from its documentation, and were then confirmed on BigQuery (2026-12-25).

The report to Postgres on 30 of these queries says 100 % with nothing by hand.

Also, `sqlglot` has no version: with 28.0.0, which pip accepts, the tool fails when it starts.

The new rows and cases then showed others, silent too:

| SQL | Right value | Given | On |
|---|---|---|---|
| `round(f)` for 2.5 | 3 | 2 | Postgres, ClickHouse |
| `last_value(n)`, `first_value(n)` on a NULL | NULL | the last or first value that isn't | ClickHouse |
| `approx_quantiles(x, 4)[offset(1)]` of 4 rows | the first | the second | ClickHouse |
| `last_value(a) over (order by b)`, without a frame | up to the current row | the whole group | Snowflake |
| `regexp_replace('hello', 'l', 'L')`, from DuckDB and Postgres | `heLlo` | `heLLo` | ClickHouse, Snowflake, Trino |
| `day_of_year(d) / 7`, from Trino | an integer | decimals | Postgres |

## What Changes

- **BREAKING** (report and output): from BigQuery, a function that was never executed on the target is reported and left as
  it is, as between the five other dialects today. It used to pass in silence, or to be written on sqlglot's word.
- The rows of the cases mix NULL and values, and cases are added for the functions people use that have none:
  `min`, `max`, `count` and their windows, `extract(week)`, `unnest`.
- The rows above are rewritten where a rule can be proven, and reported elsewhere.
- `sqlglot` is limited to the versions the campaigns were run with.
- The README says that 95 % is about the cases measured.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rewrite-strategies`: a function never executed from BigQuery is reported; the sqlglot step needs an execution.
- `dialect-knowledge`: cases with a single NULL, and shapes that change the result have their own evidence. This capability
  is still in the open change `dialect-knowledge`.
- `cli-packaging`: the version of `sqlglot` is the one that was measured.

## Impact

- `dbt_portable/sql_rewriter.py`, `reading.py`, `evidence.py`, `dialects/*.py`, `pyproject.toml`, `README.md`.
- `conformance/cases.yml`, then every file the campaigns write.
- New rows and cases need BigQuery for their expected values: ask before running it. They read no table.
- The rates of the README can go down. That is accepted: they were counting lines nobody had checked.
