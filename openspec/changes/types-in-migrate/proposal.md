## Why

Between DuckDB, Postgres, Snowflake, Trino and ClickHouse, the types of the columns decide many rewrites. `dbt-portable types` reads
them, and `migrate` uses its file. But `migrate` doesn't read them itself, and says nothing when there is no file.

| To ClickHouse, on the SQL people write | With the types | Without |
|---|---|---|
| from Trino | 95.8 % | 85.7 % |
| from Postgres | 95.8 % | 88.1 % |
| from DuckDB | 98.4 % | 91.0 % |

A user who forgets one command gets up to 10 points less, and doesn't know why.

## What Changes

- **BREAKING** (a connection is opened): `migrate`, `coexist`, `diff` and `analyze` read the types in the source database first, when
  they are missing or when a model changed since. They stayed offline before.
- `--no-types` keeps them offline. They still use the file when there is one.
- When the database doesn't answer, the command goes on without the types, and says it on the screen and in the report, with
  what to do.
- `--dry-run`, `diff` and `analyze` don't write `.dbt_portable/types.json`.
- Nothing is asked when the source is BigQuery: its rewrites don't use the types of the columns today.
- `dbt-portable types` stays, to read them alone and to see them.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `rewrite-strategies`: the types are read by the command that needs them.
- `cli-packaging`: the option `--no-types`.
- `reports`: a report says whether the types were known.

## Impact

- `dbt_portable/warehouse_types.py`, `cli.py`, `builtin_rules.py`, `audit.py`, `report.py`.
- `README.md`, `docs/architecture.md`, which says that `analyze` and `migrate` need no connection.
- A CI that runs `analyze` without a database: add `--no-types`, or accept the warning.
