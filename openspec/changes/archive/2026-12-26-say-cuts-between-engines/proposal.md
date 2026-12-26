## Why

Rows on the edge of a rounding, added to the campaigns, gave unreported values: `ceil(x / 0.7)` in 13 directions and
`round(x / 2, 2)` in 11. The notice only covered an exact source going to DuckDB. The reverse is as wrong, and
ClickHouse and Snowflake's emulator differ too.

## What Changes

- A cut decimal division is said whenever source and target differ and one of them isn't BigQuery, Postgres or Trino.
- The campaigns run rows and queries on the edge, apart from the rates: each must be right or said.
- No SQL is written differently. No change of the command line. Nothing **BREAKING**.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rewrite-strategies`: the notice of a cut division covers both ways.

## Impact

`dbt_portable/sql_rewriter.py`, `conformance/` and its measurement files, tests, README.
