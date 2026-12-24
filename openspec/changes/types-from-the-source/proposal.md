## Why

With the types of the columns, the 20 pairs are at 95 % or more. Without them, none is. The types only come
from `target/catalog.json`, and `dbt_fuel_project`, our real project, doesn't have one.

Measured on 2026-12-24, on `examples/fuel` converted to DuckDB (a prototype, outside the repository).
Findings left to a human, out of about 50 to 80 per target:

| From DuckDB to | No types | Catalog, as today | Types read in the database |
|---|---|---|---|
| ClickHouse | 11 | 7 | **5** |
| Postgres | 13 | 9 | **8** |
| Snowflake | 14 | 10 | **8** |
| Trino | 17 | 11 | **7** |
| BigQuery | 24 | 23 | 23: nothing was executed there, types can't help |

96 % of the column references get a type (246 of 257), in 48 `DESCRIBE` and 0.08 s, without reading a row.

**On `dbt_fuel_project` the types change nothing**: 2 to 5 findings by hand with or without. What is left
there is `QUALIFY` (3) and two files that can't be read. The same measure showed two defects:

1. **A type that isn't known can give a wrong value in silence.** Looked for by running the SQL of the cases
   on a text and on a number instead of a date, on the source and on the target. One case where the tool
   would have reported it with the type: `toUnixTimestamp64Milli(toDateTime64(n, 3))` from ClickHouse, where
   `n` is a number of seconds. Elsewhere the value was the same, or the target refused the SQL, which the
   build shows. `date(a)` on a text, first suspected, gives the same value from DuckDB to the Snowflake emulator.
2. **A whole file can go unchecked.** `{{ config(post_hook="... '{{ x }}' ...") }}` is cut at the first `}}`,
   so sqlglot refuses the file and nothing in it is looked at.

## What Changes

1. Fix the two defects.
2. Read the types in the source database, per model, CTEs included.
3. Without a database, use the `data_type` declared in the YAML, then the catalog.
4. `migrate` says how many columns have a known type.

Not here: `coexist`, checking that the data is the same after the migration (another project does it), and
the functions still missing from BigQuery (`raise-automatic-rate`).

## Capabilities

### Modified Capabilities
- `rewrite-strategies`: where the types come from.
- `pattern-detection`: an unknown type is reported, and nested Jinja is read.

## Impact

- `catalog.py`, `jinja_mask.py`, `sql_rewriter.py`, `builtin_rules.py`, `cli.py`.
- A new command connects to the source. The others still work without a connection.
- Replaces "Types come from dbt's catalog" of `any-source-dialect`.
