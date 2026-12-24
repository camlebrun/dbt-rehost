## Why

`migrate` is a one-way cutover, yet it wrote dbt cross-database macros such as
`{{ dbt.safe_cast('quantity', dbt.type_bigint()) }}`. Once the source is gone they serve no
purpose and make the SQL harder to read.

## What Changes

- `migrate` writes the SQL each macro renders on the target: `try_cast(quantity as bigint)`.
- Contract and seed types are written plainly (`bigint`), not as `"{{ 'bigint' }}"`.
- `coexist` is unchanged: there, the macros are what works on every dialect.

## Capabilities

### Modified Capabilities
- `rewrite-strategies`: the output of `migrate`.

## Impact

- `sql_rewriter.py`, `compile_check.py`, `rules.py`. One more `dbt compile` per `migrate` run.
