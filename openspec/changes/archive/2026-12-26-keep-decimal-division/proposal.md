## Why

A conversion to DuckDB can give other values without saying so. DuckDB divides and averages decimals in floating point,
BigQuery, Postgres and Trino don't. Measured on the same literals on 2026-12-26:

| SQL | BigQuery, Postgres, Trino | DuckDB |
|---|---|---|
| `round(x * (1 - p / 100), 2)` | 44.56 | 44.55 |
| `round(avg(y), 2)` | 1.01 | 1.00 |
| `floor(y / 3 * 3 * 100)` | 201 | 200 |
| `ceil(2.1 / 0.7)` | 3 | 4 |
| `cast(y / n * 100 as int)` | 101 | 100 |

In `examples/retail_native/postgres`, 37 rows of `int_order_items_priced` differ by one cent. From BigQuery the report
already says it for `round`, not for `floor`, `ceil` or a cast. From Postgres and Trino it says nothing.

## What Changes

- From BigQuery, Postgres or Trino to DuckDB, `round`, `floor`, `ceil` or a cast to integer over a division or an average
  that may be of decimals is listed in "Rewritten, but to check", with the reason and `decimal_division`.
- The report now shows a notice that names no engine: it was dropped, and so was the one on a ClickHouse alias.
- No SQL is written differently. No change of the command line. Nothing **BREAKING**.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rewrite-strategies`: a cut decimal division is said for DuckDB.

## Impact

`dbt_portable/sql_rewriter.py`, `dbt_portable/audit.py`, their tests, and the known limits in the README.
