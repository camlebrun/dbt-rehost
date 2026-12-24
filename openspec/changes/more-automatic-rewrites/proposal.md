## Why

Too much was left to do by hand, `migrate` suggested dbt macros it doesn't write, and the
report didn't say which model to open.

## What Changes

- More BigQuery functions are rewritten: `date_trunc`, `timestamp_trunc`, `string_agg`,
  `timestamp_diff`, `json_value`, `regexp_extract`, and backtick names that need no quotes.
- SQL written by hand is only written for a target where it was executed. Elsewhere it is
  proposed in the report.
- `migrate` proposes native SQL, never a dbt macro.
- Functions only BigQuery has (`farm_fingerprint`, `net.host`...) are reported.
- The report lists models and the lines to do by hand, with the automatic rate.
- `--model NAME` limits a command to one model.

## Capabilities

### Modified Capabilities
- `rewrite-strategies`: which functions are written, and what is only proposed.
- `reports`: models, lines, automatic rate.
- `cli-packaging`: `--model`.

## Impact

- New `native.py`. `countif` becomes `COUNT(CASE ...)` on DuckDB, to fit a `bigint` contract.
- After `coexist`, `analyze` no longer reports an expression around a converted one.
