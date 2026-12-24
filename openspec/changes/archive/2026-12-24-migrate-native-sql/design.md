## Decisions

**1. dbt renders the macro; sqlglot doesn't replace it.**
sqlglot turns BigQuery's `numeric` into a bare `decimal`, which is `DECIMAL(18,3)` on DuckDB:
decimals would be lost without an error. Rendering the macro gives exactly the SQL that the
project would have run with it, so the arbitration order and its guarantees don't change.

**2. The author's own Jinja stays.**
`cast({{ column }} as numeric)` has no value outside its model. It is rendered with a
placeholder, then put back. If the placeholder doesn't come out of the macro intact, or if the
SQL would be read as Jinja, the macro is kept.

## Risks / Trade-offs

- [Trade-off] A second `migrate` on migrated files reads target SQL as source SQL. `migrate`
  is meant to be run once, from the original.
