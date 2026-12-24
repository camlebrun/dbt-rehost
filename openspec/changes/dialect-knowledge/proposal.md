## Why

The tool leaves work to a human because it doesn't know how each warehouse behaves, not because
the SQL is hard: of 61 common BigQuery expressions, 38 are rewritten for Snowflake and 23 are
not. The same gap hides errors: sqlglot's `to_hex` compiles on Snowflake and returns another case.

## What Changes

- A knowledge base with one file per dialect: how each function behaves (NULLs, week start, whole
  units or boundaries, result type, time zone...), with the evidence for each fact.
- A shared set of cases, inputs and expected values, executed on every engine that can be.
- A function is rewritten automatically once its cases pass on the target. What is automatic
  today goes through the same cases, and becomes manual if it fails.
- When a finding stays manual, the report names the behaviour that differs.
- The automatic rate is published per target, over a fixed list of expressions.
- No option forces an unproven rewrite.

No CLI command, option or exit code changes. Some expressions rewritten today may become manual.

## Capabilities

### New Capabilities
- `dialect-knowledge`: the facts known about each dialect, their evidence, and the cases that prove them.

### Modified Capabilities
- `rewrite-strategies`: the evidence that allows an automatic rewrite, for all targets.
- `reports`: why a finding is manual, and which evidence supports a rewrite.

## Impact

- `native.py` and `hardcoded.py` move into the knowledge base; `_UNRELIABLE_NODES` too.
- New development-only tooling to run the cases: Docker for Postgres, Trino and ClickHouse. Users
  of the package need none of it.
- Depends on `more-automatic-rewrites` (PR #12).
