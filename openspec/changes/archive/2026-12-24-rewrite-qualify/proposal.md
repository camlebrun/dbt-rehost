## Why

Postgres and Trino have no `QUALIFY`. Today `migrate` only reports it, so every model that removes duplicates
that way is left to a human. On `dbt_fuel_project`, our real project, the 3 `QUALIFY` are the last SQL expressions
known to be left by hand to these two targets, once `real-project-coverage` is merged.

sqlglot already writes a subquery for it, but **some of them return other rows without an error**. Executed on
2026-12-24, the source on DuckDB, the result on Postgres and on Trino, both the same:

| Query | sqlglot's subquery |
|---|---|
| a list of columns, `where`, `group by`, two windows, a NULL condition | same rows |
| `… qualify … order by a limit 2` | **1 row instead of 2**: the limit is applied before the filter |
| `select distinct … qualify … <= 2` | **a duplicate** |
| `select -a as a … qualify row_number() over (order by a) = 1` | **another row** |
| `select * … qualify …` | **one more column** |

So it can't be switched on as it is, and what it gets right is worth writing.

## What Changes

1. `migrate` to Postgres or Trino rewrites `QUALIFY` as a subquery, for the shapes that were executed with the
   same rows. The text of the model is kept: comments, Jinja, layout.
2. The other shapes are still reported, each with its reason and what to write.
3. Whole queries are executed as cases, next to the expressions of today.
4. When the window can't tell which row comes first, the report says so: the source doesn't choose the same
   row each time either.

No breaking change: no option or output format changes. Not here: `coexist`, which keeps reporting, and
`* except (...)`, which these two targets don't have either.

Replaces section 2 of `real-project-coverage`, which waited for the measure on the project.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rewrite-strategies`: `QUALIFY` is rewritten where the target doesn't have it.

## Impact

- `sql_rewriter.py`, `sql_detector.py`, `builtin_rules.py` if it is a rule of its own.
- `conformance/`: cases that are whole queries, for `run.py` and `pairs.py`.
- 8 directions: from BigQuery, ClickHouse, DuckDB and Snowflake, to Postgres and Trino.
- From BigQuery, the expected rows need one run there: ask first.
