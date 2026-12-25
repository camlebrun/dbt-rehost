## Why

`examples/fuel` is 100 % automatic on every engine, so it no longer finds anything. A larger project, written as people write
BigQuery, found on its first run (2026-12-25) values that differ and that the report calls `run-verified`.

| BigQuery | Converted | On | Said in the report |
|---|---|---|---|
| `parse_timestamp('%Y-%m-%dT%H:%M:%SZ', x)`: 05:44:10 | 00:04:10: `DDTH` is read as a day with its suffix | Postgres | nothing |
| `cast(price as numeric)`: 74.23 | 74: `Decimal` alone has no decimals | ClickHouse | nothing |
| `round(amount * (1 - percent / 100), 2)` on NUMERIC | a cent more or less on some rows: the division gives a float | Postgres, Trino, the Snowflake emulator | nothing |
| `unix_seconds(t)` | an hour less: it reads the time zone of the session, here Paris | Trino | nothing |
| `f(a) as a, g(f(a)) as b` | refused: the second `a` is the alias | ClickHouse | nothing |
| `date_diff(a, b, year)` in a contract | refused: a float, not an integer | Postgres | nothing |
| `partition_by` with a field and a granularity | refused | DuckDB | nothing |
| `id: int64` in the `column_types` of a seed | refused | Postgres, Trino, ClickHouse | nothing |

## What Changes

- `examples/retail`: an invented shop, 8 seeds, 34 models and a snapshot. JSON, arrays, `STRUCT`, windows, time zones,
  incremental models, a contract, tests. The shapes that can't be converted are in final tables, so they hide nothing.
- `conformance/project.py --retail` builds it on BigQuery, converts it, builds it twice on each engine and compares 19 tables.
  A table that isn't built is a failure only when nothing was reported in its model, nor in what it reads.
- Fix: `int64` in the `column_types` of a seed is converted.
- The other defects get their own change: each needs cases executed on BigQuery first.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rewrite-strategies`: a second project is converted and compared; the types of a seed.

## Impact

- `examples/retail/`, `conformance/project.py`, `conformance/expected_retail.json`, `dbt_portable/rules.py`.
- BigQuery: a project for tests only, not the maintainer's data.
