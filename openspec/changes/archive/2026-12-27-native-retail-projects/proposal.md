**Abandoned on 2026-12-27.** `examples/retail_native/postgres` exists and showed what it had to: the other native
projects would cost more than they teach now. Its specs were not applied.

## Why

The 20 pairs are measured on fragments of SQL. A complete project is only measured from BigQuery: `examples/retail` exists
in that dialect alone. Nothing says what a user gets who moves a whole project from Postgres to ClickHouse.

## What Changes

- `examples/retail` written natively in DuckDB, Postgres, Snowflake, Trino and ClickHouse, by hand, never by converting it
  with the tool.
- Each native project is converted once to the 4 other dialects with the CLI, built, and its tables compared to the ones
  stored from BigQuery: 20 directions.
- With BigQuery, 30 directions: the 5 from it, measured on `examples/retail` as it is, and the 5 to it, run on a real
  BigQuery project.
- A table of results per direction: SQL with nothing to do by hand, tables built, values that differ.
- No rule changes here. What the measure finds is a later change.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `docs`: the complete project is measured from every source dialect.

## Impact

- `examples/retail_native/` (new), `conformance/project.py` (option `--source`), `docs/verification.md`, `README.md`.
- No change to `dbt_portable/`. The 5 directions to BigQuery query a real project: asked before each run.
