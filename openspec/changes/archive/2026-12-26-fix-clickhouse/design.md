## Decisions

### Where it stands in the arbitration
Step 3, hand-written rewrites by function per dialect, **never per pair**. Run-verified on ClickHouse 25.8, and emulator-verified for what
comes from Snowflake.

### The table in front of the column, not a setting
| Alternative | Why not |
|---|---|
| `prefer_column_name_to_alias = 1` | it is read when the query runs: a view would change with who reads it, and `order by` would change too |
| Another name for the alias | the next models read it |

A `{{ ref(...) }}` without a name is called `_source`. `group by` and `order by` aren't touched.

### Wider types everywhere
`Date` and `DateTime` hold 1970 to 2149 and to 2106. Out of these bounds, no error: another date. `dateTrunc` and `toStartOfMonth` give a
`Date`, so the first day is built with `makeDate32`.

### The same cases, 60 years before
A new row would also have changed the 20 pairs, whose sources have the same limits. The second run only checks what comes from BigQuery.

## Risks / Trade-offs

- [Tables stored with `Date` before this version] → `Date32` compares with `Date`, no migration is needed.
- [`asof left join` isn't written by the tool] → only the user knows that a single row is expected.
