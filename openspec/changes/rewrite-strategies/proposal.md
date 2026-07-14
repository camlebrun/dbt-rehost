## Why

Fix/rewrite output currently hardcodes the literal strings `bigquery`/`duckdb` in fix templates, and the migrate-vs-coexist decision is conflated into a single undiscoverable `fix --hybrid/--no-hybrid` flag.

## What Changes

- **BREAKING**: `fix --hybrid/--no-hybrid` is removed in favor of two explicit commands: `migrate` (one-way cutover, no source-dialect conditional preserved) and `coexist` (N-dialect ternary/dispatch, verified idempotent).
- A formal, documented arbitration procedure decides, for every non-portable expression found: dbt cross-database macro (verified via compiled output showing the adapter-dispatched macro, not just a clean exit code) → sqlglot transpile (with mandatory Jinja-masking) → manual hardcode (last resort, empirically verified via `dbt show`/`dbt run` when the question is a runtime value, not just syntax).
- Rewrite output is parametrized on whatever source/target dialects are configured — no code path only works for a specific pair such as `bigquery`/`duckdb`.
- New `verify` (recompile and diff across all configured dialects, non-zero exit on drift, CI-friendly) and `diff --out <file>` (persist a Markdown source-vs-fixed diff) commands.

## Capabilities

### New Capabilities
- `rewrite-strategies`: explicit `migrate` (one-way cutover) and `coexist` (N-dialect ternary) rewrite modes, decoupled from detection, applying the macro→sqlglot→hardcode arbitration procedure and producing dialect-parametrized output.

## Impact

- Removes `fix --hybrid/--no-hybrid`; existing callers (currently only this repo's own historical usage — `dbt_fuel_project` keeps using the frozen v0 script output) must migrate to `migrate`/`coexist`.
- Depends on `pattern-detection` (consumes its `Finding`s) and `type-function-probing` (consumes its confidence tiers).
