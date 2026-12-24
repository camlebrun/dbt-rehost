## Why

The 20 pairs are at 95 % or more on our own cases. On a real project it is less. `analyze` on
`dbt_fuel_project` (68 files), from DuckDB to the five others, on 2026-12-24: 64 findings, 42 automatic
(65.6 %), **22 left to a human**. None is a function that was never executed.

| Findings | What | Why it is manual today |
|---|---|---|
| 5 | `cast(null as {{ dbt.type_string() }})` | probably a false alarm: dbt already gives the type |
| 4 | `date(price_last_update)` to Snowflake | the type of the column decides, or nothing is proven |
| 4 | `incremental_strategy: merge`, `unique_key` without a strategy | depends on the adapter |
| 3 | `QUALIFY` to Postgres and Trino | it doesn't exist there: a subquery is needed |
| 3 | `'current_date()'` in a Jinja string | never rewritten, on purpose |
| 2 | files sqlglot can't read | nothing in them is checked |
| 1 | `order by` to BigQuery | nothing was executed towards BigQuery |

### Why 65.6 % here and 95 % on the cases

They don't divide by the same thing. A case counts every expression, `sum(a)` included. `analyze` counts
only what it reports: SQL that needs nothing isn't there. And with five targets at once, a finding is
manual as soon as one of them is. Counted as the cases are, one target at a time, on the 112
expressions of the files that can be read:

| From DuckDB to | Findings rewritten | Expressions with nothing to do by hand | Expressions left |
|---|---|---|---|
| BigQuery | 0 of 13 | **94.6 %** | 6 |
| ClickHouse | 38 of 47 | 95.5 % | 5 |
| Postgres | 21 of 31 | 97.3 % | 3 |
| Snowflake | 6 of 18 | 95.5 % | 5 |
| Trino | 16 of 33 | **92.9 %** | 8 |

Not in the last two columns: SQL in Jinja strings, incremental strategies, and the 2 unreadable files.
Nor does it say the values are right: the project wasn't built on these targets.

## What Changes

1. Remove the false alarms.
2. Rewrite `QUALIFY` where it doesn't exist, or say exactly what to write.
3. Measure the tool on a real project, with a floor of 95 % per target, counted by expression.
4. Execute the five directions towards BigQuery, where nothing was.

## Capabilities

### Modified Capabilities
- `pattern-detection`: no finding for a type that dbt gives.
- `rewrite-strategies`: `QUALIFY`, and the rate on a real project.

## Impact

- `sql_detector.py`, `sql_rewriter.py`, `conformance/project.py`.
- BigQuery is queried, without reading a table: ask before each run.
