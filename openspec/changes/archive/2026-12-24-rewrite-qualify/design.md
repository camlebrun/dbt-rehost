## Context

`SqlRewriter` replaces expressions, each at its place. `QUALIFY` is the first rewrite that changes the whole
`SELECT` around it. Its text holds Jinja and comments, so it can't be printed again by sqlglot.

The three `QUALIFY` of `dbt_fuel_project` have the same shape: a list of plain columns, one source, an optional
`where`, `row_number() … = 1`, at the end of the model. The one of `examples/shop` adds expressions with an alias.

## Goals / Non-Goals

**Goals:** nothing by hand for these four models. No rewrite that returns other rows.

**Non-Goals:** every `QUALIFY`. `coexist`. Sources that have none.

## Decisions

### The subquery computes the condition, the outer query filters

```sql
select a, b from (            -- added: the names of the columns
select a, b                   -- the text of the model, unchanged
, (row_number() over (partition by a order by b desc) = 1) as dbt_portable_kept
from t
where b > 5
) as dbt_portable_rows
where dbt_portable_kept
```

The whole condition is one boolean, so `or`, two windows or `<= 3` need no case of their own, and a NULL
condition removes the row as `QUALIFY` does. Executed on 7 shapes on 2026-12-24: same rows on Postgres and Trino.

When the condition only reads aliases of the `SELECT` (`qualify n <= 2`), it goes to the outer `where` as it is:
an alias can't be read in the `SELECT` that makes it. If the table also has a column `n`, DuckDB and Snowflake filter on
the column, and ClickHouse on the alias (executed on 2026-12-24). The SQL doesn't show it, so the rewrite is in
"Rewritten, but to check", except from ClickHouse and BigQuery, which reads the alias too.

| Alternative | Why not |
|---|---|
| sqlglot's `eliminate_qualify` | wrong rows for `limit`, `distinct` and a reused alias, and it loses the layout |
| `distinct on` | Postgres only, and only for `= 1` |
| A CTE | needs a free name, and a place before the CTEs of the model |

### Three insertions, not a new text
Before `select`, before its `from`, and in place of `qualify …`. The rest isn't touched. What is inside the
condition (`nulls first`, functions) is rewritten first, as in any enclosing expression today.

### What stays by hand

| Shape | Why |
|---|---|
| `select *`, `t.*` | the outer query would show the added column |
| A column without a name, or a name given twice | the outer query can't ask for it |
| `distinct`, or `order by` / `limit` after it | they come after `QUALIFY`, so they would have to move out |
| A name of the condition that is an alias of another expression | DuckDB and Snowflake read the column, ClickHouse the alias |
| Aliases and windows both in the condition | the alias can't be read there |
| A Jinja block in the list of columns, or around one of the three places | the names depend on it |

Each has its own advice in the report. `order by` and `limit` could be moved out later: no model needs it yet.

### Where it stands in the arbitration
No dbt macro exists, and sqlglot's version is known to change the rows, so this is step 3, a hand-written rewrite:
it needs an execution. One rule for the targets without `QUALIFY` (`_HAS_QUALIFY`), **no table per pair**.

| Source | Confidence, to Postgres and Trino |
|---|---|
| DuckDB, ClickHouse | run-verified |
| Snowflake | emulator-verified |
| BigQuery | run-verified: its rows are in `conformance/expected_queries.json` |

### Cases that are whole queries
The cases of today are expressions in one `select`. `conformance/queries.yml` holds full statements, on the same rows.
`conformance/queries.py` executes them on the source and on the target, compares the rows without their order, and
writes `dbt_portable/queries.json`, which the tool reads: a direction that isn't there is reported. They don't
count in the rates of the README, which are about expressions.

### Equal rows
In two of the three models, `order by last_update_date` is also in `partition by`: all the rows of a group are
equal, and the source itself may keep any of them. The rewrite is right, but a comparison after the migration may
show another row. When every key of `order by` is in `partition by`, or there is none, `migrate` rewrites and the
report puts it in "Rewritten, but to check".

## Risks / Trade-offs

- [The end of the `SELECT` is misread] → the result must be read again by sqlglot, with the same columns, else it is reported.
- [A model already has a column named `dbt_portable_kept`] → reported.
- [Ties that can't be seen in the SQL] → the README says so: only the case above is certain.
- [BigQuery bills what is scanned] → the cases are a CTE of a few rows, no table is read. Ask anyway.
