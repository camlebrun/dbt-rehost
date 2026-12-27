**Postponed on 2026-12-27.** ADR 1 rules out the rewrites that could give another value, and the casts left in the
example depend on values the tool doesn't read. The lines are warned. Its specs were not applied.

## Why

Converted from Postgres to DuckDB, `examples/retail_native/postgres` leaves 36 lines by hand and 6 models don't build.
The tool is meant to fix what it can prove, and to warn about the rest.

## What Changes

- What the project leaves by hand is rewritten where the values were executed on both engines: casts to `decimal`,
  divisions, JSON access, `to_char` formats, JSON and array functions.
- What can't be proven stays by hand, with its warning. `initcap` may be one of them. So does a rewrite that could give
  another value on rare data, such as `->>` and `#>>`: see `suggest-the-sql` (ADR 1).
- A rewrite that needs a choice the source doesn't make, such as a number of decimals, isn't written: the line stays by
  hand with the suggested SQL (`docs/adr/0001-write-only-what-the-source-says.md`).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rewrite-strategies`: constructs of Postgres are rewritten from executed evidence.

## Impact

`reading.py`, `dialects/`, `conformance/`, the measurement files, README rates.
