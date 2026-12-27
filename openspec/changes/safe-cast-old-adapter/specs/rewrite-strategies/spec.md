## ADDED Requirements

### Requirement: An execution doesn't stand for another adapter's safe_cast
The system SHALL NOT write `dbt.safe_cast`, or what it renders, when the installed adapter renders it without returning NULL on
failure, even if the macro was executed with another version of the adapter.

#### Scenario: An older adapter
- **WHEN** `migrate` or `coexist` rewrites `safe_cast(a as int64)` to DuckDB with an adapter that renders `dbt.safe_cast` as `cast`
- **THEN** the SQL for DuckDB is `TRY_CAST`

#### Scenario: Another dialect of the run
- **WHEN** `dbt.safe_cast` renders a plain `cast` on Postgres only
- **THEN** the DuckDB branch still uses the macro
