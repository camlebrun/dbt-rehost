## Decisions

### Where it stands in the arbitration
Step 3 for what is new, hand-written rewrites by function per dialect, **never per pair**. Where a dbt macro or sqlglot gave BigQuery's
values, it is kept (steps 1 and 2). Run-verified, and emulator-verified on Snowflake.

### A calendar by day or week only
After January 31 and February 29, BigQuery gives March 31, and others March 29. By month stays by hand.

### On ClickHouse and Snowflake, a calendar can't read a column
It is a subquery there. With a column in its bounds, it stays by hand.

### `format` with `%d` and `%s` only
Their arguments are an integer and a text, printed the same everywhere. BigQuery gives NULL when one is NULL, and so does `||`, not
`CONCAT`. The emulator of Snowflake has a `FORMAT` that Snowflake doesn't: the rewrite is written anyway.

### A text with its own time zone
`timestamp('2024-01-01 10:00:00+02')` is read in that zone by BigQuery, and not by the type without time zone used elsewhere. It is listed
in "Rewritten, but to check".

## Risks / Trade-offs

- [More SQL is written, so more can be wrong] → each shape has cases executed on BigQuery and on the engine.
- [ClickHouse has no `cume_dist` in 25.8, and leaves NULLs out of an array] → by hand there.
