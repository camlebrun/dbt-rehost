## Why

`examples/retail` found values that differ after `migrate`, and that the report of `v1.1.0` calls `run-verified`. This breaks the
first rule of the tool. The sessions of the campaigns were also all in UTC, so a rewrite that reads the time zone of the session
looked right.

| SQL | Right | Given | On |
|---|---|---|---|
| `parse_timestamp('%Y-%m-%dT%H:%M:%SZ', x)` | 05:44:10 | 00:04:10 | Postgres |
| `cast(price as numeric)` | 74.23 | 74 | ClickHouse |
| `unix_seconds(t)`, session in Paris | the epoch | an hour less | Trino |
| `datetime(t, 'Europe/Paris')`, session in Paris | the time in Paris | the time in UTC | DuckDB |
| `to_unixtime(t)`, from Trino | depends on its session | the epoch in UTC | DuckDB, Postgres |
| `round(a * (1 - b / 100), 2)`, halfway | depends on the types | the other side | Postgres, Trino, the Snowflake emulator |

## What Changes

- The letters of a date format are written as a text for Postgres and Snowflake, and such a format has its own evidence.
- A NUMERIC keeps 6 decimals on ClickHouse, as on the others.
- An epoch and a local time no longer read the session on Trino and DuckDB.
- `to_unixtime(t)` from Trino is reported.
- `round` over a division or an average is listed in "Rewritten, but to check": the types decide of the halves.
- The campaigns run with a session in Paris on DuckDB, Postgres and Trino.

Nothing is **BREAKING**.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rewrite-strategies`: formats, epochs, decimals and rounding.
- `dialect-knowledge`: the session of the campaigns. This capability is still in the open change `dialect-knowledge`.

## Impact

- `dbt_portable/sql_detector.py`, `evidence.py`, `reading.py`, `sql_rewriter.py`, `dialects/`.
- `conformance/run.py`, `cases.yml` (7 cases), `equivalents.yml`, `project.py`, and what the campaigns write.
