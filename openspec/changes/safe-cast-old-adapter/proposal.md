## Why

`dbt-duckdb` 1.11.1, the newest one Python 3.10 installs, renders `dbt.safe_cast` as a plain `cast`. The tool sees it, but the
recorded execution, made with 1.12.0, wins: `safe_cast` is written as `cast`, and a model fails on a bad value instead of
returning NULL.

## What Changes

- `dbt.safe_cast` is written only when what the installed adapter renders returns NULL on failure, whatever was executed.
- Otherwise the next step is tried: `TRY_CAST` from `sqlglot`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rewrite-strategies`: a recorded execution doesn't allow a `safe_cast` macro that the installed adapter renders as a cast.

## Impact

`dbt_portable/sql_rewriter.py`, its tests. No rule, evidence or rate changes: the campaigns run with a working macro.
