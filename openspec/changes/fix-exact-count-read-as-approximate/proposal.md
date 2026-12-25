## Why

From Postgres, `count(distinct x)` was written `approx_count_distinct(x)` on DuckDB and Snowflake, `APPROX_DISTINCT` on
Trino and `uniq` on ClickHouse, and reported as checked by execution. Found on a complete project: 48 customers for 49.
Postgres has no approximate count, so BigQuery's `approx_count_distinct` is written exactly there, and `chain.py` read
this backwards. The rows of the campaign are too few for the two counts to differ.

## What Changes

- An exact count is never read as the case of an approximate one.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rewrite-strategies`: a rewrite never turns an exact function into an approximate one.

## Impact

`dbt_portable/chain.py`, `tests/test_chain.py`. A project converted from Postgres with an earlier version has to be checked.
