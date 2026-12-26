## Decision

A function whose value differs between warehouses gets its own SQL in `native.py`, per target.
The project's rule stands: no hand-written rewrite without a real execution. Only DuckDB can be
executed in the tests, so Snowflake gets proposals until someone runs them there.

## Limits

On `examples/shop`, 50 of 53 findings are automatic for Snowflake (94.3 %). The three others are
`string_agg`, `regexp_contains` and `approx_quantiles`, all three with proposed SQL.
