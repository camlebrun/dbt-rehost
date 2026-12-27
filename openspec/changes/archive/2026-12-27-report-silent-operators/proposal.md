## Why

Operators of Postgres are left as written and not reported, though the target can't run them or gives another value:
`#>>`, `#>`, `@>`, `<@`, `&&`, `~*`, `!~`, `<<`, `&`, `|`, `#`. Measured on 2026-12-27 on DuckDB, Snowflake's emulator,
Trino and ClickHouse.

## What Changes

- Such an operator is warned about. This change writes no other SQL: see `rewrite-postgres-constructs`.
- BigQuery was not measured as a target: every one of these operators is warned about there.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `pattern-detection`: an operator of Postgres is found like a function.

## Impact

`sql_rewriter.py`, its tests, the measurement files.
