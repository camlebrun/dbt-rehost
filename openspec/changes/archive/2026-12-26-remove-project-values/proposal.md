## Why

Values of one private project are built into the tool and apply to anyone's. Reproduced on 2026-12-27: a source with
`error_after: {count: 49, period: hour}`, converted from BigQuery to DuckDB, gets
`external_location: read_parquet('s3://my-bucket/...')`. It reads someone else's bucket.

## What Changes

- Remove the built-in rules `source-external-location` and the seed column types of two named seeds
  (`dbt_portable/rules.py`). The project that needs them declares them as its own rules.
- A test fails when a built-in rule holds a value of one project.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rule-registry`: a built-in rule holds no value of one project.

## Impact

`rules.py`, `builtin_rules.py`, `tests/test_rules.py`, `rules list`, `docs/custom-macros.md` or the rules docs.
`examples/fuel` has no `error_after` nor these seeds. A fix: the two rules could only be right for one project.
