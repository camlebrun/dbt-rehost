## Why

At least 95 % of the listed functions must be rewritten without hand work, on every target.
From BigQuery, only DuckDB gets there:

| Target | Proven today | Rate | Needed for 95 % |
|---|---|---|---|
| DuckDB | 162 of 170 | 95.3 % | 0 |
| Trino | 159 | 93.5 % | 3 more |
| Postgres | 157 | 92.4 % | 5 more |
| ClickHouse | 155 | 91.2 % | 7 more |
| Snowflake (emulator) | 154 | 90.6 % | 8 more |

## What Changes

- A test fails when a target is under 95 %. The rate counts functions, over every function of
  `cases.yml`: a case can't be removed to raise it.
- Rules are added for TIME, BYTES, JSON arrays and arrays turned into text.
- What still differs between the emulator and Snowflake is written down, not hidden.

No proof is relaxed: a rewrite is still written only if it was executed.

## Capabilities

### Modified Capabilities
- `dialect-knowledge`: a minimum rate per target.

## Impact

- `dbt_portable/dialects/*.py`, `evidence.json`, `tests/test_conformance.py`.
- New edge cases need BigQuery for their expected values: ask before running it.
- Depends on `dialect-knowledge`.
