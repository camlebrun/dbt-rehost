## Why

`coexist` always leaves `QUALIFY` by hand for Postgres and Trino. `examples/fuel` converted with `coexist` doesn't build on
Postgres for this reason. The documentation says it would need two versions of the whole `SELECT`. It doesn't: the
subquery that `migrate` writes is plain SQL, which the dialects that have `QUALIFY` read too.

Tried on 2026-12-25 with the 14 queries of `conformance/queries.yml`, converted once for Postgres and Trino, from DuckDB,
ClickHouse and the Snowflake emulator: the same rows on the five engines, the source included. Then from BigQuery, the
same day, with 3 more queries: the same rows, on BigQuery too.

## What Changes

- `coexist --rewrite-qualify` writes the subquery of `migrate`, once, for the source and every target. Also accepted by
  `diff --mode coexist`.
- Without the option, `coexist` still reports it, and the report names the option.
- It changes SQL that works in production on the source. So it is only written when the source and every target of the
  run were executed with the same rows, and never when the source itself could answer differently.
- With it, a name that needs quotes is reported when the dialects of the run don't write them the same way.
- Fix, `migrate`: ``select id as `Total` `` with a `QUALIFY`, from BigQuery to Postgres, gave SQL that Postgres refuses.
  The outer query now loses the quotes as the inner one does.

Nothing is **BREAKING**: the option is off by default.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rewrite-strategies`: `coexist` can write `QUALIFY` as a subquery; a quoted name can be a reason to report it.
- `cli-packaging`: the option `--rewrite-qualify`.

## Impact

- `dbt_portable/qualify.py`, `sql_rewriter.py`, `scanner.py`, `builtin_rules.py`, `cli.py`.
- `conformance/queries.py` and `project.py`, then `queries.json`, written by the campaign.
- The rewritten queries have to run on BigQuery once: ask before. They read no table.
- `README.md`, `docs/arbitration.md`, `docs/promise-95.md`, `docs/verification.md`.
- The 95 % promise doesn't change: it is about `migrate`.
