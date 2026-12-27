## Context

`docs/adr/0002-read-dbt-metadata-first.md`. Checked on 2026-12-27:

- `warehouse_types.py` keeps the parents found in `manifest["nodes"]` only. A source is in `manifest["sources"]`: it is
  left out today, and raw tables are where a precision is declared. It has to be added, with its `identifier`.
- `queries().redefined` is empty for `select a::numeric as a`, and for `with c as (select a as a from t)`: it can't tell
  whether a name was defined again. The link needs its own check.
- `kind("numeric(12,2)")` is `numeric`: keeping the precision in the stored type changes no other rule.
- `decimal(12, 2)` on DuckDB gave the values of Postgres on the rows tried, sum and product included.

## Goals / Non-Goals

**Goals:** a declared precision of Postgres reaches the rewrite.
**Non-Goals:** other sources, not measured; guessing a precision; following a column through several CTEs.

## Decisions

- **Link by column lineage, with sqlglot, only when certain:** the column cast comes from one column of one parent
  relation or source. Alternative: by name only, rejected: nothing says today that a name wasn't defined again.
  To be tried in task 1.3 before it is relied on.
- **Keep the stored format readable:** the precision stays in the type text, `numeric(12,2)`; `kind()` ignores it already.

## Risks / Trade-offs

- [A wrong link writes too few decimals, silently] → abstain on any doubt, and prove the written values on the engines.
- [No column of the example declares a precision] → one is added, or nothing proves it.
