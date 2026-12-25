## Context

`migrate` writes `QUALIFY` as a subquery that computes the condition, and an outer query that filters (see the archived
change `rewrite-qualify`). `_check_qualify` refuses to do it with `coexist`. The difference between the two modes: with
`migrate` the source is left behind, with `coexist` it keeps running the new text, often in production.

## Goals / Non-Goals

**Goals:** one text that gives the same rows on the source and on every target of the run.

**Non-Goals:** more shapes than `migrate`. A `QUALIFY` that `migrate` leaves by hand stays by hand. Sources never executed
(Databricks, Redshift). The rest of what `coexist` leaves by hand.

## Decisions

### One text, not a condition on `target.type`

| Alternative | Why not |
|---|---|
| `{% if target.type == ... %}` around two versions of the `SELECT` | every later change to the model is made twice, and the two versions drift apart |
| A dbt macro | none exists, and the tool writes no macro file in a project |
| Always rewrite, without an option | it changes the source's SQL and makes it longer: the user must ask for it |

What is inside the subquery is converted as `coexist` does today, macros and conditions included.

### Where it stands in the arbitration

Step 3, a hand-written rewrite, as with `migrate`: no dbt macro exists, and sqlglot's version changes the rows. **No table per
pair is written by hand.** `queries.json` is what the campaign executed, by source then by engine, as today. It gains the
engines that have `QUALIFY`, the source included.

| Engine that runs the new text | Confidence |
|---|---|
| DuckDB, ClickHouse, Postgres, Trino | run-verified |
| BigQuery | run-verified, once the queries are run on it |
| Snowflake | emulator-verified |

The finding carries the lowest confidence of the run.

### Every dialect of the run must be proven

The verdict is asked for the source and for each target, not only for those without `QUALIFY`. One is missing, or gave other
rows: reported, and the report names it. If every target has `QUALIFY`, nothing is touched, even with the option.

### Stricter than `migrate` on an alias

`qualify n = 1`, where `n` is an alias: if the table also has a column `n`, DuckDB and Snowflake filter on the column. The
subquery filters on the alias. Executed on DuckDB: `(2, 2)` before, `(1, 1)` after. `migrate` writes it and says to
check. With `coexist` it would change the tables of the source, so from these two it is reported.
BigQuery and ClickHouse read the alias, so nothing changes for them.

Rows that nothing tells apart stay in "Rewritten, but to check": the source already keeps any of them.

### A name in quotes

The outer query writes the names again. BigQuery reads `"Total"` as a text: `select "Total"` would give the word on each
row, without an error. So with `coexist`, a name that needs quotes is written only if all the dialects of the run write
it the same way. Otherwise it is reported, with the advice to give a plain alias. A reserved name (`user`) follows the
same rule, and is reported when Snowflake is in the run: it stores `as user` as `USER`, which `"user"` doesn't find.

`Total` needs no quotes: the inner query already loses them, and the outer one now does too. It used to keep them, with
`migrate` as well. Executed on 2026-12-25: Postgres answered `column "Total" does not exist`.

| Alternative | Why not |
|---|---|
| `{{ adapter.quote('Total') }}` | right on each engine, but Snowflake then tells `Total` from `TOTAL`: more cases to prove for a rare name |

## Risks / Trade-offs

- [The source's SQL is changed in production] → an option, `--dry-run` first, and the source is executed too.
- [Snowflake is only an emulator] → the confidence says so, as everywhere.
- [The new text could read more data on BigQuery] → the inner `where` doesn't move, so the partitions should be filtered as
  before. To check with a dry run on a partitioned table, which is free.
- [Longer SQL to maintain] → said in the README, next to the option.
- [Run twice] → no `QUALIFY` is left, so the file doesn't change. Tested: from ClickHouse, the second run turned the added
  condition into an integer, which the outer `where` can't read. It is now left as it is.
- [Towards BigQuery] → the order of NULLs was never executed there, so BigQuery is only measured as a source. A run
  that has it as a target is reported.
