**Postponed on 2026-12-27.** The adapter gives the precision, and no column of the examples declares one: no gain to
show yet. See ADR 2. Its specs were not applied.

## Why

`price::numeric` is left by hand towards DuckDB even when `price` is declared `numeric(12,2)` in Postgres: the types
read today say `numeric`. The precision is in dbt's metadata of the relation.

## What Changes

- The columns of the relations and sources a model reads are asked to the adapter, with their precision. No row is read.
- A cast to `numeric` of a column whose precision is certain is written `decimal(p, s)` towards DuckDB.
- Any doubt leaves the line by hand, as today.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `type-function-probing`: the declared precision of a column is read from the relation.

## Impact

`warehouse_types.py`, `.dbt_portable/types.json` (a column keeps its precision), `reading.py`, their tests, an example
column declared `numeric(12,2)`.
