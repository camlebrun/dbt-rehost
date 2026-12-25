## Why

`--target bigquery` was accepted, and nothing had ever been executed there: from the 5 other dialects, 54 to 78 % of the
SQL people write came out right, and some values were wrong without a word.

## What Changes

- BigQuery is a target of the campaigns: `run.py bigquery`, `equivalents.py --bigquery`, `pairs.py --bigquery`. It queries a
  real project, on literal rows, and is only run when asked.
- What people write on each dialect gets its BigQuery form in `equivalents.yml`, kept only when BigQuery returns the same values.
- Toward BigQuery, an `order by` that doesn't say where NULLs go is written with a first key `x is null`: BigQuery refuses
  `NULLS LAST` in a window that sums and in an aggregate.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rewrite-strategies`: BigQuery is a proven target.

## Impact

`dbt_portable/sql_rewriter.py`, `evidence.json`, `equivalents.json`, `executed.json`, `conformance/`, README.
